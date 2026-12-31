"""Writes to the discussion thread of a ticket."""

from __future__ import annotations

import re
from html import escape
from typing import Optional
from typing import Sequence
from typing import Tuple

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface

_HANDLE = re.compile(r"[A-Za-z]\w{3,31}", re.ASCII)


class TicketThread:
    """Renders people and issues as Telegram HTML and replies in the thread."""

    def __init__(
        self,
        messenger: MessengerInterface,
        tracker: IssueTrackerInterface,
        people: PeopleDirectoryInterface,
        tickets: TicketRepositoryInterface,
    ) -> None:
        """Keep the ports.

        Args:
            messenger: Telegram.
            tracker: Jira, for links.
            people: Team members.
            tickets: Ticket store, to know the bot's messages again.
        """
        self._messenger = messenger
        self._tracker = tracker
        self._people = people
        self._tickets = tickets

    def link(self, issue_key: str) -> str:
        """Return an HTML link to an issue.

        Args:
            issue_key: The issue.

        Returns:
            An anchor.
        """
        return f'<a href="{escape(self._tracker.link(issue_key))}">{escape(issue_key)}</a>'

    def person(self, person: Person) -> str:
        """Return an HTML mention of a person.

        Args:
            person: The person.

        Returns:
            A handle, a mention by id when the stored handle is missing or not
            a valid one, or a plain name.
        """
        name = escape(person.display_name or person.jira_username or fa.TICKET_UNASSIGNED)
        if person.telegram_username and _HANDLE.fullmatch(person.telegram_username):
            return f"@{escape(person.telegram_username)}"
        if person.telegram_id:
            return f'<a href="tg://user?id={person.telegram_id}">{name}</a>'
        return name

    def mention(self, jira_username: Optional[str]) -> str:
        """Return an HTML mention of a Jira user.

        Args:
            jira_username: Jira username, or None.

        Returns:
            A mention, the username itself, or the words for "nobody".
        """
        if not jira_username:
            return fa.TICKET_UNASSIGNED
        return self.person(self._people.by_jira(jira_username) or Person(jira_username=jira_username))

    async def say(self, ticket: Ticket, text: str, buttons: Sequence[Tuple[str, str]] = ()) -> bool:
        """Reply in the thread of a ticket.

        Args:
            ticket: The ticket.
            text: Telegram HTML.
            buttons: Label and callback data of each button.

        Returns:
            Whether the message was delivered.
        """
        if ticket.group_id is None or ticket.thread_id is None:
            LOGGER.warning(f"Ticket {ticket.issue_key} has no discussion thread yet; message not sent")
            return False
        sent = await self._messenger.send(ticket.group_id, text, reply_to=ticket.thread_id, buttons=buttons)
        if sent is None:
            return False
        self._tickets.remember_answer(ticket, sent)
        return True

    async def tell(self, jira_username: str, text: str) -> bool:
        """Send a private message to a Jira user, if Telegram allows it.

        Args:
            jira_username: The addressee.
            text: Telegram HTML.

        Returns:
            Whether the message was delivered.
        """
        person = self._people.by_jira(jira_username)
        if person is None or person.telegram_id is None:
            LOGGER.info(f"No Telegram id for {jira_username}; private message skipped")
            return False
        delivered = await self._messenger.send_direct(person.telegram_id, text)
        if not delivered:
            LOGGER.warning(f"Private message to {jira_username} was not delivered")
        return delivered
