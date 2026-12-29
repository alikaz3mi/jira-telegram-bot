"""Keeps two jobs from changing the same ticket at once."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import DefaultDict
from typing import Tuple

from jira_telegram_bot.entities.ticketing import Ticket


class TicketLocks:
    """One lock per ticket.

    A command writes to Jira and then to the store. The Jira sync running
    between the two would announce the bot's own change as somebody else's.
    """

    def __init__(self) -> None:
        """Start without locks."""
        self._locks: DefaultDict[Tuple[int, int], asyncio.Lock] = defaultdict(asyncio.Lock)

    def of(self, ticket: Ticket) -> asyncio.Lock:
        """Return the lock of a ticket.

        Args:
            ticket: The ticket.

        Returns:
            Its lock, to be used with ``async with``.
        """
        return self._locks[(ticket.post.channel_id, ticket.post.post_id)]
