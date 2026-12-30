"""Notices when the assignee cannot go on without an answer."""

from __future__ import annotations

from typing import List

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import QuestionKind
from jira_telegram_bot.entities.ticketing import RecordedMessage
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.post_text import hide_private_data
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import same_user

_WAITING = "waiting"

WAITING_QUESTION = DecisionQuestion(
    kind=QuestionKind.YES_NO,
    instructions=(
        "A developer works on an issue that a support agent reported. These are the developer's latest "
        "messages to support, usually in Persian, oldest first; support has not replied since. Is it now "
        "support's turn: does the developer need them to answer, send or check something, with the customer "
        "or in the customer's settings, before the issue can move on?"
    ),
    options={
        "true": "They ask support for information, a login, a screenshot, a test, or a step on the customer's side",
        "false": "They report progress, promise a time, say it is fixed, talk to a colleague, or it is unclear",
    },
)


class FollowQuestionsUseCase:
    """While an answer is missing, the poster is reminded and not the assignee.

    Read from the stored conversation, so it does not matter whether the
    message arrived a second or an hour ago.
    """

    def __init__(
        self,
        routing: TicketRouting,
        tickets: TicketRepositoryInterface,
        decisions: DecisionModelInterface,
        threshold: float,
    ) -> None:
        """Keep the collaborators.

        Args:
            routing: The technical team; anybody else can give the answer.
            tickets: Ticket store.
            decisions: Jev, behind its routes.
            threshold: Lowest probability that counts as waiting.
        """
        self._routing = routing
        self._tickets = tickets
        self._decisions = decisions
        self._threshold = threshold

    async def execute(self, ticket: Ticket) -> Ticket:
        """Bring the waiting mark up to date, the ticket's lock held.

        Args:
            ticket: The ticket.

        Returns:
            The ticket, marked while the assignee waits for an answer.
        """
        no_question = same_user(ticket.assignee, ticket.reviewer) or not (ticket.assignee and ticket.reviewer)
        if ticket.stage is not TicketStage.OPEN or no_question:
            return ticket
        asked = self._unanswered(ticket)
        if not asked:
            return self._tickets.update(ticket, waiting_since=None) if ticket.waiting_since else ticket
        newest = asked[-1].sent_at
        if ticket.waiting_checked and newest <= ticket.waiting_checked:
            return ticket
        state = {"issue": ticket.summary, "messages": [hide_private_data(message.text) for message in asked]}
        try:
            decision = await self._decisions.decide(state, {_WAITING: WAITING_QUESTION})
        except DecisionError as error:
            LOGGER.warning(f"{ticket.issue_key}: open question not judged: {error}")
            return ticket
        probability = decision.answers[_WAITING].confidence
        LOGGER.info(f"{ticket.issue_key}: waiting for {ticket.reviewer} judged {probability:.2f} by {decision.route}")
        return self._tickets.update(
            ticket,
            waiting_since=newest if probability >= self._threshold else None,
            waiting_checked=newest,
        )

    def _unanswered(self, ticket: Ticket) -> List[RecordedMessage]:
        """Return the assignee's messages since support last wrote; colleagues are left out."""
        asked: List[RecordedMessage] = []
        for message in self._tickets.messages(ticket, None, ticket.stage_since):
            if same_user(message.jira_username, ticket.assignee):
                asked.append(message)
            elif same_user(message.jira_username, ticket.reviewer) or not self._is_technical(message):
                asked = []
        return asked

    def _is_technical(self, message: RecordedMessage) -> bool:
        """Return whether a team member wrote a message."""
        return any(same_user(message.jira_username, member) for member in self._routing.team)
