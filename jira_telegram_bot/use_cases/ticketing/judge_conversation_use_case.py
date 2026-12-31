"""Reads out of the conversation whether a resolve step has happened."""

from __future__ import annotations

from typing import Optional

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import QuestionKind
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.post_text import hide_private_data
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import ResolveTicketUseCase
from jira_telegram_bot.use_cases.ticketing.resolved_words import mentions_resolved
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import same_user

_DONE = "done"

FIXED_QUESTION = DecisionQuestion(
    kind=QuestionKind.YES_NO,
    instructions=(
        "These are messages, usually in Persian, by the person assigned to fix the issue, oldest first. "
        "Taken together, do they say that the work is finished?"
    ),
    options={
        "true": "The last word is that it is fixed, done, deployed or no longer happens",
        "false": "Still working on it, a plan, a promise, a question, a partial fix, or unclear",
    },
)
CONFIRMED_QUESTION = DecisionQuestion(
    kind=QuestionKind.YES_NO,
    instructions=(
        "These are messages, usually in Persian, by the person who reported the issue, written after the "
        "developer said it is fixed, oldest first. Taken together, do they confirm that it now works?"
    ),
    options={
        "true": "The last word is that it works, is solved or can be closed, or they simply thank for the fix",
        "false": "It still fails, will check later, a new problem, a question, or unclear",
    },
)
SOLVED_QUESTION = DecisionQuestion(
    kind=QuestionKind.YES_NO,
    instructions=(
        "These are messages, usually in Persian, by the person who reported the issue, oldest first. "
        "Nobody has reported a fix yet. Taken together, do they say that the whole issue is solved now?"
    ),
    options={
        "true": "The last word is that the issue is solved and nothing is left to do",
        "false": "Only a part is solved, it still fails, a condition, a question, about something else, or unclear",
    },
)


class JudgeConversationUseCase:
    """Only the responsible person's own messages are shown to the model.

    Authors are matched here, so nobody can talk the model into closing
    somebody else's ticket. Below the threshold nothing happens.
    """

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        decisions: DecisionModelInterface,
        resolve: ResolveTicketUseCase,
        threshold: float,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            decisions: Jev, behind its routes.
            resolve: The two steps.
            threshold: Lowest probability that counts as yes.
        """
        self._tickets = tickets
        self._decisions = decisions
        self._resolve = resolve
        self._threshold = threshold

    async def execute(self, ticket: Ticket) -> Ticket:
        """Take every step the conversation supports.

        Args:
            ticket: An unresolved ticket, its lock held.

        Returns:
            The ticket afterwards.
        """
        if ticket.stage is TicketStage.OPEN:
            ticket = await self._judge(ticket, ticket.assignee, FIXED_QUESTION)
        if ticket.stage is TicketStage.OPEN and self._poster_mentions_a_fix(ticket):
            ticket = await self._judge(ticket, ticket.reviewer, SOLVED_QUESTION)
        if ticket.stage is TicketStage.REVIEW:
            ticket = await self._judge(ticket, ticket.reviewer, CONFIRMED_QUESTION)
        return ticket

    def _poster_mentions_a_fix(self, ticket: Ticket) -> bool:
        """Return whether the poster's last message is worth a question while no fix is reported."""
        if ticket.reviewer is None or same_user(ticket.reviewer, ticket.assignee):
            return False
        messages = self._tickets.messages(ticket, ticket.reviewer, ticket.stage_since)
        return bool(messages) and mentions_resolved(messages[-1].text)

    async def _judge(self, ticket: Ticket, author: Optional[str], question: DecisionQuestion) -> Ticket:
        """Ask one question about one person's messages.

        Args:
            ticket: The ticket.
            author: Jira username whose messages count.
            question: The question.

        Returns:
            The ticket, moved on when the answer is a confident yes.
        """
        if author is None or ticket.reason_asked:
            return ticket
        messages = self._tickets.messages(ticket, author, ticket.stage_since)
        if not messages or (ticket.checked_until and messages[-1].sent_at <= ticket.checked_until):
            return ticket
        state = {
            "issue": hide_private_data(ticket.post.text) or ticket.summary,
            "messages": [hide_private_data(message.text) for message in messages],
        }
        try:
            decision = await self._decisions.decide(state, {_DONE: question})
        except DecisionError as error:
            LOGGER.warning(f"{ticket.issue_key} not judged: {error}")
            return ticket
        probability = decision.answers[_DONE].confidence
        LOGGER.info(f"{ticket.issue_key}: {ticket.stage.value} step judged {probability:.2f} by {decision.route}")
        ticket = self._tickets.update(ticket, checked_until=messages[-1].sent_at)
        if probability < self._threshold:
            return ticket
        if question is SOLVED_QUESTION:
            return await self._resolve.confirm_solved(ticket, Person(jira_username=author), messages[-1].sent_at)
        if ticket.stage is TicketStage.OPEN:
            return await self._resolve.report_fixed(ticket, None, claimed_at=messages[-1].sent_at)
        return await self._resolve.approve(ticket, None)
