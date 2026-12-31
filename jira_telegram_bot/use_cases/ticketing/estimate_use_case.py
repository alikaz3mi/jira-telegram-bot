"""Keeps the time the assignee promises, and reminds them when it comes."""

from __future__ import annotations

from datetime import datetime
from datetime import timezone
from html import escape
from typing import Optional
from zoneinfo import ZoneInfo

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import QuestionKind
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TrackerUnavailable
from jira_telegram_bot.use_cases.ticketing.post_text import hide_private_data
from jira_telegram_bot.use_cases.ticketing.ticket_list import channel_link
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import TicketPermissions
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import same_user
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread
from jira_telegram_bot.utils.persian_time import find_time
from jira_telegram_bot.utils.persian_time import write_time

_PROMISED = "promised"

PROMISE_QUESTION = DecisionQuestion(
    kind=QuestionKind.YES_NO,
    instructions=(
        "The person assigned to fix an issue wrote this message, usually in Persian. It mentions a time or a "
        "duration. Is that the time by which they expect to have the issue fixed or finished?"
    ),
    options={
        "true": "They say when it will be fixed, done or ready, or how much longer the work will take",
        "false": (
            "The time is about something else: time already spent, when the problem happens or happened, "
            "opening hours, a meeting, a delay inside the product, or it is unclear"
        ),
    },
)


class EstimateUseCase:
    """The time is calculated in code; the model only says whether it is a promise."""

    def __init__(
        self,
        routing: TicketRouting,
        tickets: TicketRepositoryInterface,
        tracker: IssueTrackerInterface,
        decisions: DecisionModelInterface,
        permissions: TicketPermissions,
        thread: TicketThread,
        locks: TicketLocks,
        threshold: float,
    ) -> None:
        """Keep the collaborators.

        Args:
            routing: Channels, for the timezone.
            tickets: Ticket store.
            tracker: Jira, for the due date.
            decisions: Jev, behind its routes.
            permissions: Who may do what.
            thread: Thread writer.
            locks: One lock per ticket.
            threshold: Lowest probability that counts as a promise.
        """
        self._zone = ZoneInfo(routing.timezone)
        self._tickets = tickets
        self._tracker = tracker
        self._decisions = decisions
        self._permissions = permissions
        self._thread = thread
        self._locks = locks
        self._threshold = threshold

    async def execute(self, ticket: Ticket, text: str, author: Optional[str], written_at: datetime) -> Ticket:
        """Look for a promise in a message, the ticket's lock held.

        Args:
            ticket: The ticket.
            text: The message.
            author: Jira username of the writer.
            written_at: When it was written.

        Returns:
            The ticket, with the estimate when the assignee gave one.
        """
        if ticket.stage is not TicketStage.OPEN or not same_user(author, ticket.assignee):
            return ticket
        moment = find_time(text, written_at.astimezone(self._zone))
        if moment is None or not await self._promised(ticket, text):
            return ticket
        return await self._keep(ticket, moment, written_at)

    async def set(self, ticket: Ticket, text: str, actor: Person, written_at: datetime) -> Ticket:
        """Handle the /eta command, the ticket's lock held.

        Args:
            ticket: The ticket.
            text: What follows the command.
            actor: Who sent it.
            written_at: When it was sent.

        Returns:
            The ticket, with the estimate unless it was refused.
        """
        if ticket.stage is not TicketStage.OPEN:
            in_review = ticket.stage is TicketStage.REVIEW
            await self._thread.say(ticket, fa.TICKET_ALREADY_REVIEW if in_review else fa.TICKET_ALREADY_CLOSED)
            return ticket
        if not ticket.assignee:
            await self._thread.say(ticket, fa.TICKET_NO_ASSIGNEE)
            return ticket
        if not self._permissions.may_fix(ticket, actor):
            assignee = self._thread.mention(ticket.assignee)
            await self._thread.say(ticket, fa.TICKET_ONLY_ASSIGNEE.format(assignee=assignee))
            return ticket
        moment = find_time(text, written_at.astimezone(self._zone))
        if moment is None:
            await self._thread.say(ticket, fa.TICKET_ESTIMATE_USAGE)
            return ticket
        return await self._keep(ticket, moment, written_at)

    async def notify_due(self) -> None:
        """Tell every assignee whose time has come, once."""
        now = datetime.now(timezone.utc)
        for ticket in self._tickets.unresolved():
            if not self._is_due(ticket, now):
                continue
            async with self._locks.of(ticket):
                ticket = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
                if self._is_due(ticket, now):
                    await self._notify(ticket)

    def written(self, ticket: Ticket) -> str:
        """Return the estimate of a ticket for people to read.

        Args:
            ticket: The ticket.

        Returns:
            The time, or the words for "not set".
        """
        return write_time(ticket.estimate_at.astimezone(self._zone)) if ticket.estimate_at else fa.TICKET_UNASSIGNED

    @staticmethod
    def _is_due(ticket: Ticket, now: datetime) -> bool:
        """Return whether the assignee must be told now."""
        return (
            ticket.stage is TicketStage.OPEN
            and ticket.estimate_at is not None
            and ticket.estimate_at <= now
            and not ticket.estimate_notified
        )

    async def _notify(self, ticket: Ticket) -> None:
        """Remind the assignee in the thread and privately."""
        LOGGER.info(f"{ticket.issue_key}: estimated time of {ticket.assignee} has come")
        ticket = self._tickets.update(ticket, estimate_notified=True)
        link = self._thread.link(ticket.issue_key)
        delivered = await self._thread.say(
            ticket,
            fa.TICKET_ESTIMATE_DUE.format(
                assignee=self._thread.mention(ticket.assignee),
                link=link,
                post=channel_link(ticket),
            ),
        )
        if not delivered:
            self._tickets.update(ticket, estimate_notified=False)
            return
        if ticket.assignee:
            await self._thread.tell(
                ticket.assignee,
                fa.TICKET_ESTIMATE_DUE_DIRECT.format(
                    link=link,
                    summary=escape(ticket.summary),
                    post=channel_link(ticket),
                ),
            )

    async def _keep(self, ticket: Ticket, moment: datetime, written_at: datetime) -> Ticket:
        """Save an estimate, repeat it so a misread time is noticed, and make it the due date.

        While Jira has not taken an earlier estimate, that one stays the first answer.
        """
        waiting = ticket.pending_due_date and ticket.estimate_at and ticket.estimate_given_at
        ticket = self._tickets.update(
            ticket,
            estimate_at=moment,
            estimate_given_at=ticket.estimate_given_at if waiting else written_at.astimezone(self._zone),
            estimate_notified=False,
            pending_due_date=moment.date().isoformat(),
        )
        LOGGER.info(f"{ticket.issue_key}: {ticket.assignee} expects to be done by {moment.isoformat()}")
        await self._thread.say(ticket, fa.TICKET_ESTIMATE_SET.format(time=self.written(ticket)))
        return await self.send_due_date(ticket)

    async def send_due_date(self, ticket: Ticket) -> Ticket:
        """Write a waiting due date to Jira, the ticket's lock held.

        Args:
            ticket: The ticket.

        Returns:
            The ticket; the date still waits when Jira is down.
        """
        due_date = ticket.pending_due_date
        if due_date is None or ticket.issue_key is None:
            return ticket
        if ticket.estimate_at is None:
            return self._tickets.update(ticket, pending_due_date=None)
        try:
            await self._tracker.set_due_date(ticket.issue_key, due_date, ticket.estimate_given_at)
        except TrackerUnavailable as error:
            LOGGER.warning(f"{ticket.issue_key} gets its due date later: {error}")
            return ticket
        except Exception as error:
            LOGGER.error(f"{ticket.issue_key} does not accept the due date {due_date}: {error}")
            await self._thread.say(ticket, fa.TICKET_DUE_REFUSED)
            return self._tickets.update(ticket, pending_due_date=None)
        LOGGER.info(f"{ticket.issue_key}: due date is {due_date}")
        return self._tickets.update(ticket, due_date=due_date, pending_due_date=None)

    async def _promised(self, ticket: Ticket, text: str) -> bool:
        """Ask the model whether the time in a message is a promise."""
        state = {"message": hide_private_data(text), "issue": ticket.summary}
        try:
            decision = await self._decisions.decide(state, {_PROMISED: PROMISE_QUESTION})
        except DecisionError as error:
            LOGGER.warning(f"{ticket.issue_key}: possible estimate not judged: {error}")
            return False
        probability = decision.answers[_PROMISED].confidence
        LOGGER.info(f"{ticket.issue_key}: estimate judged {probability:.2f} by {decision.route}")
        return probability >= self._threshold
