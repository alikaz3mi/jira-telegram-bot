"""Repeats the changes Jira could not take while it was down."""

from __future__ import annotations

from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.assign_ticket_use_case import AssignTicketUseCase
from jira_telegram_bot.use_cases.ticketing.record_thread_message_use_case import RecordThreadMessageUseCase
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks


class CatchUpJiraUseCase:
    """Runs before Jira is read, or the sync would take the old assignee for a change."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        assign: AssignTicketUseCase,
        record: RecordThreadMessageUseCase,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            assign: Assignment.
            record: Mirrors messages.
            locks: One lock per ticket.
        """
        self._tickets = tickets
        self._assign = assign
        self._record = record
        self._locks = locks

    async def execute(self) -> None:
        """Send waiting comments and assignments; stops at the first sign that Jira is still down."""
        await self._record.retry_pending()
        for ticket in self._tickets.unresolved():
            if ticket.pending_assignee is None:
                continue
            async with self._locks.of(ticket):
                current = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
                await self._assign.retry_pending(current)
