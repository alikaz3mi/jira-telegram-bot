"""Gives a ticket to the person who is asked, or who answers first."""

from __future__ import annotations

import re
from typing import List
from typing import Optional

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import QuestionKind
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.assign_ticket_use_case import AssignTicketUseCase
from jira_telegram_bot.use_cases.ticketing.post_text import hide_private_data
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import same_user
from jira_telegram_bot.utils.persian_text import normalize

_HANDED_OVER = "handed_over"
_PERSIAN_MARKS = re.compile("[،؛؟٪«»]")
_HANDLE = re.compile(r"(?<!\w)@(\w{4,})")

HANDOVER_QUESTION = DecisionQuestion(
    kind=QuestionKind.YES_NO,
    instructions=(
        "This message, usually in Persian, is about a support issue and contains the name of a technical "
        "colleague. Does the writer want that colleague to handle or check the issue?"
    ),
    options={
        "true": "The colleague is addressed, asked to look at it, or named as the one who should do it",
        "false": (
            "The name belongs to a customer or somebody else, the colleague is only quoted or thanked, "
            "or did something in the past, or it is unclear"
        ),
    },
)


class AutoAssignUseCase:
    """Only members of the technical team are ever assigned.

    An @mention in an unassigned ticket is unmistakable and counts at once.
    A written name is not: customers and support staff share surnames with the
    team. Nor is a mention in a ticket somebody already works on. For those
    the model has to agree that the issue is handed over.
    """

    def __init__(
        self,
        routing: TicketRouting,
        tickets: TicketRepositoryInterface,
        people: PeopleDirectoryInterface,
        decisions: DecisionModelInterface,
        assign: AssignTicketUseCase,
        threshold: float,
    ) -> None:
        """Keep the collaborators.

        Args:
            routing: The technical team.
            tickets: Ticket store.
            people: Team members in Telegram and Jira.
            decisions: Jev, behind its routes.
            assign: Assignment.
            threshold: Lowest probability that counts as handed over.
        """
        self._routing = routing
        self._tickets = tickets
        self._people = people
        self._decisions = decisions
        self._assign = assign
        self._threshold = threshold

    async def execute(
        self,
        ticket: Ticket,
        text: str,
        author: Optional[str],
        mentioned: Optional[Person] = None,
    ) -> Ticket:
        """Read one message, the ticket's lock held.

        Args:
            ticket: The ticket.
            text: The post or a message below it.
            author: Jira username of the writer, when known.
            mentioned: Person mentioned without a handle.

        Returns:
            The ticket, assigned when the message settles who takes it.
        """
        if ticket.issue_key is None or ticket.stage is not TicketStage.OPEN:
            return ticket
        by_handle = self._mentioned(text, mentioned)
        target = by_handle or self._named(text)
        if target and same_user(target, ticket.pending_assignee or ticket.assignee):
            return ticket
        if target and ((by_handle and not (ticket.assignee or ticket.pending_assignee)) or await self._handed_over(ticket, text, target)):
            return await self._give(ticket, target)
        return await self._first_answer(ticket, author)

    async def catch_up(self, ticket: Ticket) -> Ticket:
        """Assign from answers already given, for a ticket nobody has, its lock held.

        Args:
            ticket: The ticket.

        Returns:
            The ticket, assigned when a team member has written in it.
        """
        if ticket.issue_key is None or ticket.stage is not TicketStage.OPEN:
            return ticket
        ticket = await self._assign.retry_pending(ticket)
        for message in self._tickets.messages(ticket, None, ticket.stage_since):
            if not ticket.assignee:
                ticket = await self._first_answer(ticket, message.jira_username)
        return ticket

    async def _first_answer(self, ticket: Ticket, author: Optional[str]) -> Ticket:
        """Give an unassigned ticket to the team member who answered; the poster is not an answer."""
        member = self._member(author)
        if ticket.assignee or ticket.pending_assignee or member is None or same_user(member, ticket.post.author.jira_username):
            return ticket
        return await self._give(ticket, member)

    async def _give(self, ticket: Ticket, member: str) -> Ticket:
        """Assign a ticket to a team member."""
        LOGGER.info(f"{ticket.issue_key} goes to {member} by itself")
        return await self._assign.execute(ticket, self._people.by_jira(member) or Person(jira_username=member))

    async def _handed_over(self, ticket: Ticket, text: str, member: str) -> bool:
        """Ask the model whether a message gives the ticket to a member."""
        names = self._routing.team[member]
        state = {
            "message": hide_private_data(text),
            "colleague": names[0] if names else member,
            "issue": ticket.summary,
        }
        try:
            decision = await self._decisions.decide(state, {_HANDED_OVER: HANDOVER_QUESTION})
        except DecisionError as error:
            LOGGER.warning(f"{ticket.issue_key}: mention of {member} not judged: {error}")
            return False
        probability = decision.answers[_HANDED_OVER].confidence
        LOGGER.info(f"{ticket.issue_key}: handover to {member} judged {probability:.2f} by {decision.route}")
        return probability >= self._threshold

    def _mentioned(self, text: str, mentioned: Optional[Person]) -> Optional[str]:
        """Return the only team member mentioned by handle or link."""
        people = [self._people.by_handle(handle) for handle in _HANDLE.findall(text)]
        if mentioned:
            people.append(self._people.identify(mentioned))
        return self._only([self._member(person.jira_username) for person in people if person])

    def _named(self, text: str) -> Optional[str]:
        """Return the only team member whose name is written out."""
        words = f" {normalize(_PERSIAN_MARKS.sub(' ', text))} "
        found = [
            member for member, names in self._routing.team.items() if any(f" {normalize(n)} " in words for n in names)
        ]
        return self._only(found)

    def _member(self, jira_username: Optional[str]) -> Optional[str]:
        """Return the username as the team lists it, or None for anybody else."""
        return next((member for member in self._routing.team if same_user(member, jira_username)), None)

    @staticmethod
    def _only(members: List[Optional[str]]) -> Optional[str]:
        """Return the single distinct member; two people are nobody's ticket."""
        distinct = {member for member in members if member}
        return distinct.pop() if len(distinct) == 1 else None
