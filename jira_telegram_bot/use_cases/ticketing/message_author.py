"""Finds out who wrote a message, also when an admin writes as the group."""

from __future__ import annotations

from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import ThreadMessage
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface


class MessageAuthor:
    """Telegram hides which admin wrote as the group, so the channel names one."""

    def __init__(self, routing: TicketRouting, people: PeopleDirectoryInterface) -> None:
        """Keep the collaborators.

        Args:
            routing: Channels, for their anonymous admin.
            people: Team members.
        """
        self._routing = routing
        self._people = people

    def of(self, message: ThreadMessage, ticket: Ticket) -> Person:
        """Return the author of a message.

        Args:
            message: A message in the thread of the ticket.
            ticket: The ticket.

        Returns:
            The person; without a Jira username when nobody can be named. A
            message sent as some other channel names nobody.
        """
        if not message.anonymous:
            return self._people.identify(message.author)
        channel = self._routing.find(ticket.post.channel_id)
        if not message.as_group or channel is None or not channel.anonymous_admin:
            return message.author
        return self._people.by_jira(channel.anonymous_admin) or Person(jira_username=channel.anonymous_admin)
