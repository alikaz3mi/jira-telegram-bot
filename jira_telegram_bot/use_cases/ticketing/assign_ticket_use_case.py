"""Gives a ticket to somebody."""

from __future__ import annotations

from html import escape

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread


class AssignTicketUseCase:
    """Any team member may assign; the change is visible in the thread."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        tracker: IssueTrackerInterface,
        thread: TicketThread,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            tracker: Jira.
            thread: Thread writer.
        """
        self._tickets = tickets
        self._tracker = tracker
        self._thread = thread

    async def execute(self, ticket: Ticket, assignee: Person) -> Ticket:
        """Assign a ticket, its lock held.

        Args:
            ticket: The ticket.
            assignee: A member with a Jira username.

        Returns:
            The updated ticket.
        """
        try:
            await self._tracker.assign(ticket.issue_key, assignee.jira_username)
        except Exception as error:
            LOGGER.error(f"Could not assign {ticket.issue_key} to {assignee.jira_username}: {error}")
            await self._thread.say(ticket, fa.TICKET_JIRA_FAILED)
            return ticket
        ticket = self._tickets.update(ticket, assignee=assignee.jira_username)
        await self.announce(ticket)
        return ticket

    async def announce(self, ticket: Ticket) -> None:
        """Tell the thread and the new assignee.

        Args:
            ticket: A ticket whose assignee just changed.
        """
        link = self._thread.link(ticket.issue_key)
        await self._thread.say(
            ticket,
            fa.TICKET_ASSIGNED.format(link=link, assignee=self._thread.mention(ticket.assignee)),
        )
        if ticket.assignee:
            await self._thread.tell(
                ticket.assignee,
                fa.TICKET_ASSIGNED_DIRECT.format(link=link, summary=escape(ticket.summary)),
            )
