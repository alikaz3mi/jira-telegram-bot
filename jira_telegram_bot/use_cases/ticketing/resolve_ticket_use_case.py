"""The two-step resolve: the assignee reports the fix, the poster confirms it."""

from __future__ import annotations

from datetime import datetime
from datetime import timezone
from html import escape
from typing import Optional

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TrackerUnavailable
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import TicketPermissions
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread

REVIEW_STATUSES = ("Review",)
DONE_STATUSES = ("Done",)
REOPEN_STATUSES = ("To Do", "In Progress", "Backlog")
REASON_CALLBACK = "ticket_reason"
BOT_COMMENT_HEADER = "h6. Ticket bot:"


class ResolveTicketUseCase:
    """Every method expects the ticket's lock to be held and the ticket to have an issue.

    ``actor`` is None when the decision model read the step out of the
    conversation; its evidence was already filtered by author.
    """

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        tracker: IssueTrackerInterface,
        permissions: TicketPermissions,
        thread: TicketThread,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            tracker: Jira.
            permissions: Who may do what.
            thread: Thread writer.
        """
        self._tickets = tickets
        self._tracker = tracker
        self._permissions = permissions
        self._thread = thread

    async def report_fixed(
        self,
        ticket: Ticket,
        actor: Optional[Person],
        claimed_at: Optional[datetime] = None,
    ) -> Ticket:
        """Step one. Asks for the reason first when Jira has the field and it is empty.

        Args:
            ticket: The ticket.
            actor: Who reports the fix, or None for the model.
            claimed_at: When the assignee said so; now by default.

        Returns:
            The ticket, in review unless something is missing.
        """
        if ticket.stage is not TicketStage.OPEN:
            in_review = ticket.stage is TicketStage.REVIEW
            await self._thread.say(ticket, fa.TICKET_ALREADY_REVIEW if in_review else fa.TICKET_ALREADY_CLOSED)
            return ticket
        if actor and not self._permissions.may_fix(ticket, actor):
            await self._refuse_fix(ticket)
            return ticket
        ticket = self._tickets.update(ticket, fix_claimed_at=claimed_at or datetime.now(timezone.utc))
        if await self.reason_missing(ticket):
            return await self.ask_reason(ticket)
        return await self._to_review(ticket, actor)

    async def reason_missing(self, ticket: Ticket) -> bool:
        """Return whether the assignee still has to choose a reason.

        Args:
            ticket: The ticket.

        Returns:
            False when a reason is set or this issue has no such field.
        """
        return not ticket.root_cause and bool(await self._tracker.root_causes(ticket.issue_key))

    async def ask_reason(self, ticket: Ticket) -> Ticket:
        """Show the reasons as buttons.

        Args:
            ticket: The ticket.

        Returns:
            The updated ticket.
        """
        options = await self._tracker.root_causes(ticket.issue_key)
        buttons = [(name, f"{REASON_CALLBACK}:{option}:{ticket.issue_key}") for option, name in options.items()]
        text = fa.TICKET_ASK_REASON.format(
            assignee=self._thread.mention(ticket.assignee),
            link=self._thread.link(ticket.issue_key),
        )
        delivered = await self._thread.say(ticket, text, buttons=buttons)
        return self._tickets.update(ticket, reason_asked=delivered)

    async def choose_reason(self, ticket: Ticket, option_id: str, actor: Person) -> Ticket:
        """Save the chosen reason and continue with the step that waited for it.

        Args:
            ticket: The ticket.
            option_id: Jira option id from the button.
            actor: Who pressed the button.

        Returns:
            The updated ticket.
        """
        if ticket.stage is TicketStage.CLOSED:
            await self._thread.say(ticket, fa.TICKET_ALREADY_CLOSED)
            return ticket
        if not self._permissions.may_fix(ticket, actor):
            await self._refuse_fix(ticket)
            return ticket
        reason = (await self._tracker.root_causes(ticket.issue_key)).get(option_id)
        if reason is None:
            await self._thread.say(ticket, fa.TICKET_REASON_INVALID)
            return ticket
        try:
            await self._tracker.set_root_cause(ticket.issue_key, option_id)
        except Exception as error:
            return await self._jira_failed(ticket, error)
        ticket = self._tickets.update(ticket, root_cause=reason, reason_asked=False, checked_until=None)
        await self._thread.say(ticket, fa.TICKET_REASON_SET.format(reason=escape(reason)))
        if ticket.stage is TicketStage.OPEN and ticket.fix_claimed_at:
            return await self._to_review(ticket, actor)
        return ticket

    async def approve(self, ticket: Ticket, actor: Optional[Person]) -> Ticket:
        """Step two. Closes the ticket.

        Args:
            ticket: The ticket.
            actor: Who confirms, or None for the model.

        Returns:
            The ticket, closed unless something is missing.
        """
        if ticket.stage is not TicketStage.REVIEW:
            closed = ticket.stage is TicketStage.CLOSED
            await self._thread.say(ticket, fa.TICKET_ALREADY_CLOSED if closed else fa.TICKET_NOT_IN_REVIEW)
            return ticket
        if actor and not self._permissions.may_approve(ticket, actor):
            await self._thread.say(
                ticket,
                fa.TICKET_ONLY_REVIEWER.format(reviewer=self._thread.mention(ticket.reviewer)),
            )
            return ticket
        if await self.reason_missing(ticket):
            await self._thread.say(ticket, fa.TICKET_REASON_NEEDED)
            return await self.ask_reason(ticket)
        try:
            status = await self._tracker.move(ticket.issue_key, DONE_STATUSES)
        except Exception as error:
            return await self._jira_failed(ticket, error)
        ticket = self._enter(ticket, TicketStage.CLOSED, status)
        await self._note(ticket, f"confirmed by {self._name(actor, ticket.reviewer)}")
        message = fa.TICKET_RESOLVED if actor else fa.TICKET_RESOLVED_BY_MODEL
        await self._thread.say(ticket, message.format(link=self._thread.link(ticket.issue_key)))
        return ticket

    async def confirm_solved(self, ticket: Ticket, actor: Person, said_at: datetime) -> Ticket:
        """Close a ticket on the word of the poster, also when no fix was reported.

        Args:
            ticket: The ticket.
            actor: Who says it is solved.
            said_at: When.

        Returns:
            The ticket, closed unless the reason is still missing.
        """
        if ticket.stage is TicketStage.REVIEW:
            return await self.approve(ticket, actor)
        ticket = self._tickets.update(
            ticket,
            confirmed_at=said_at,
            fix_claimed_at=ticket.fix_claimed_at or said_at,
        )
        if await self.reason_missing(ticket):
            return ticket if ticket.reason_asked else await self.ask_reason(ticket)
        return await self._to_review(ticket, actor)

    async def reopen(self, ticket: Ticket, actor: Person) -> Ticket:
        """Send a ticket back to work.

        Args:
            ticket: The ticket.
            actor: Who reopens it.

        Returns:
            The open ticket.
        """
        if ticket.stage is TicketStage.OPEN:
            await self._thread.say(ticket, fa.TICKET_ALREADY_OPEN)
            return ticket
        if not self._permissions.may_reopen(ticket, actor):
            await self._thread.say(
                ticket,
                fa.TICKET_ONLY_REVIEWER.format(reviewer=self._thread.mention(ticket.reviewer)),
            )
            return ticket
        try:
            status = await self._tracker.move(ticket.issue_key, REOPEN_STATUSES)
        except Exception as error:
            return await self._jira_failed(ticket, error)
        ticket = self._enter(ticket, TicketStage.OPEN, status)
        await self._note(ticket, f"reopened by {self._name(actor, None)}")
        await self._thread.say(
            ticket,
            fa.TICKET_REOPENED.format(
                link=self._thread.link(ticket.issue_key),
                assignee=self._thread.mention(ticket.assignee),
            ),
        )
        return ticket

    def _enter(self, ticket: Ticket, stage: TicketStage, status: str) -> Ticket:
        """Store a stage change.

        The review starts when the fix was reported, not when the bot noticed:
        a poster who answered in between must still be heard.

        Args:
            ticket: The ticket.
            stage: New stage.
            status: New Jira status.

        Returns:
            The updated ticket.
        """
        now = datetime.now(timezone.utc)
        since = (ticket.fix_claimed_at or now) if stage is TicketStage.REVIEW else now
        return self._tickets.update(
            ticket,
            stage=stage,
            status=status,
            stage_since=since,
            checked_until=None,
            reason_asked=False,
            estimate_at=None,
            waiting_since=None,
            fix_claimed_at=ticket.fix_claimed_at if stage is TicketStage.REVIEW else None,
            confirmed_at=None,
        )

    async def _to_review(self, ticket: Ticket, actor: Optional[Person]) -> Ticket:
        """Move a ticket to review, and on to done when the reviewer has already confirmed."""
        confirmed = ticket.confirmed_at is not None
        try:
            status = await self._tracker.move(ticket.issue_key, REVIEW_STATUSES)
        except Exception as error:
            return await self._jira_failed(ticket, error)
        ticket = self._enter(ticket, TicketStage.REVIEW, status)
        await self._note(ticket, f"fix reported by {self._name(actor, ticket.assignee)}")
        if confirmed:
            return await self.approve(ticket, Person(jira_username=ticket.reviewer))
        await self.call_reviewer(ticket)
        return ticket

    async def call_reviewer(self, ticket: Ticket) -> None:
        """Ask the reviewer to check the fix.

        Args:
            ticket: A ticket in review.
        """
        await self._thread.say(
            ticket,
            fa.TICKET_IN_REVIEW.format(
                link=self._thread.link(ticket.issue_key),
                reviewer=self._thread.mention(ticket.reviewer),
            ),
        )

    async def _refuse_fix(self, ticket: Ticket) -> None:
        """Say who may take the assignee's step."""
        text = fa.TICKET_ONLY_ASSIGNEE.format(assignee=self._thread.mention(ticket.assignee))
        await self._thread.say(ticket, text if ticket.assignee else fa.TICKET_NO_ASSIGNEE)

    async def _jira_failed(self, ticket: Ticket, error: Exception) -> Ticket:
        """Report a refused change instead of pretending it worked."""
        LOGGER.error(f"Jira refused a change on {ticket.issue_key}: {error}")
        unavailable = isinstance(error, TrackerUnavailable)
        await self._thread.say(ticket, fa.TICKET_JIRA_DOWN if unavailable else fa.TICKET_JIRA_FAILED)
        return ticket

    async def _note(self, ticket: Ticket, text: str) -> None:
        """Leave a trace in Jira; the bot account hides who really acted."""
        try:
            await self._tracker.add_comment(ticket.issue_key, f"{BOT_COMMENT_HEADER} {text}")
        except Exception as error:
            LOGGER.error(f"Could not note '{text}' on {ticket.issue_key}: {error}")

    @staticmethod
    def _name(actor: Optional[Person], judged: Optional[str]) -> str:
        """Name the actor for the Jira note."""
        if actor is None:
            return f"[~{judged}] in the Telegram thread, read by the decision model"
        return f"[~{actor.jira_username}]"
