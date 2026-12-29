"""Connects the automatic forward of a post to its ticket."""

from __future__ import annotations

from jira_telegram_bot.entities.ticketing import PostCopy
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.announce_ticket_use_case import AnnounceTicketUseCase


class LinkThreadUseCase:
    """Telegram copies each channel post to the linked group; that copy starts the thread."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        announce: AnnounceTicketUseCase,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            announce: Tells the thread.
        """
        self._tickets = tickets
        self._announce = announce

    async def execute(self, copy: PostCopy) -> None:
        """Remember a copy and announce the ticket if it is ready.

        Args:
            copy: The copy of a post in the discussion group.
        """
        ticket = self._tickets.link_copy(copy)
        if ticket and ticket.issue_key and not ticket.announced:
            await self._announce.execute(ticket)
