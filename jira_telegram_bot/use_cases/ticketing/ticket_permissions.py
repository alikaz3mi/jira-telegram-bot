"""Who may take which step. Decided here, never by a model."""

from __future__ import annotations

from typing import Optional

from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketRouting


def same_user(first: Optional[str], second: Optional[str]) -> bool:
    """Compare two Jira usernames.

    Args:
        first: A username or None.
        second: A username or None.

    Returns:
        True only when both are known and equal, ignoring case.
    """
    return bool(first and second) and first.lower() == second.lower()


class TicketPermissions:
    """The assignee says it is fixed, the poster confirms, a manager may stand in for either."""

    def __init__(self, routing: TicketRouting) -> None:
        """Keep the channel configuration.

        Args:
            routing: Channels, for their managers.
        """
        self._routing = routing

    def may_fix(self, ticket: Ticket, person: Person) -> bool:
        """Return whether a person may take the assignee's step."""
        return same_user(person.jira_username, ticket.assignee) or self._is_manager(ticket, person)

    def may_approve(self, ticket: Ticket, person: Person) -> bool:
        """Return whether a person may take the poster's step."""
        return same_user(person.jira_username, ticket.reviewer) or self._is_manager(ticket, person)

    def may_reopen(self, ticket: Ticket, person: Person) -> bool:
        """Return whether a person may reopen a ticket."""
        return self.may_fix(ticket, person) or self.may_approve(ticket, person)

    def _is_manager(self, ticket: Ticket, person: Person) -> bool:
        """Return whether a person manages the channel of a ticket."""
        channel = self._routing.find(ticket.post.channel_id)
        return channel is not None and any(same_user(person.jira_username, name) for name in channel.managers)
