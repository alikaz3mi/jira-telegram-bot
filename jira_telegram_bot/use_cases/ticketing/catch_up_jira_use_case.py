"""Repeats the changes Jira could not take while it was down."""

from __future__ import annotations

from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.assign_ticket_use_case import AssignTicketUseCase
from jira_telegram_bot.use_cases.ticketing.estimate_use_case import EstimateUseCase
from jira_telegram_bot.use_cases.ticketing.plan_ticket_use_case import PlanTicketUseCase
from jira_telegram_bot.use_cases.ticketing.record_thread_message_use_case import RecordThreadMessageUseCase
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks


class CatchUpJiraUseCase:
    """Runs before Jira is read, or the sync would take the old assignee for a change."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        assign: AssignTicketUseCase,
        estimate: EstimateUseCase,
        plan: PlanTicketUseCase,
        record: RecordThreadMessageUseCase,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            assign: Assignment.
            estimate: Promised times, which are the due dates.
            plan: Puts issues in the active sprint.
            record: Mirrors messages.
            locks: One lock per ticket.
        """
        self._tickets = tickets
        self._assign = assign
        self._estimate = estimate
        self._plan = plan
        self._record = record
        self._locks = locks

    async def execute(self) -> None:
        """Send waiting comments, assignments, due dates and sprints; stops at the first sign that Jira is still down."""
        await self._record.retry_pending()
        for ticket in self._tickets.unresolved():
            if not (ticket.pending_assignee or ticket.pending_due_date or ticket.sprint_pending):
                continue
            async with self._locks.of(ticket):
                current = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
                current = await self._assign.retry_pending(current)
                current = await self._estimate.send_due_date(current)
                await self._plan.execute(current)
