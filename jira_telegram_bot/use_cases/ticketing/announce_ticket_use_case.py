"""Tells the discussion thread that its issue exists."""

from __future__ import annotations

from html import escape

from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread


class AnnounceTicketUseCase:
    """Runs from both sides, because either may finish last.

    The issue may exist before Telegram forwards the post to the group, or
    the forward may arrive while Jira is still working.
    """

    def __init__(self, tickets: TicketRepositoryInterface, thread: TicketThread) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            thread: Thread writer.
        """
        self._tickets = tickets
        self._thread = thread

    async def execute(self, ticket: Ticket) -> Ticket:
        """Announce a ticket once, when both the issue and the thread are known.

        Args:
            ticket: The ticket.

        Returns:
            The ticket, with its thread filled in when known.
        """
        ticket = self._tickets.get(ticket.post.channel_id, ticket.post.post_id) or ticket
        forward = self._tickets.forward_of(ticket.post.channel_id, ticket.post.message_ids)
        if forward is None or ticket.issue_key is None or ticket.announced:
            return ticket
        if ticket.thread_id is not None:
            forward = (ticket.group_id, ticket.thread_id)
        ticket = self._tickets.update(ticket, group_id=forward[0], thread_id=forward[1], announced=True)
        delivered = await self._thread.say(
            ticket,
            fa.TICKET_CREATED.format(
                link=self._thread.link(ticket.issue_key),
                summary=escape(ticket.summary),
                issue_type=escape(ticket.issue_type),
                assignee=self._thread.mention(ticket.assignee),
                reviewer=self._thread.mention(ticket.reviewer),
            ),
        )
        return ticket if delivered else self._tickets.update(ticket, announced=False)
