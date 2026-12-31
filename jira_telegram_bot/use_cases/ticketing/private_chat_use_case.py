"""Answers people who write to the bot in private."""

from __future__ import annotations

from datetime import datetime
from datetime import timezone

from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.ticket_list import responsible
from jira_telegram_bot.use_cases.ticketing.ticket_list import ticket_line
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import same_user

MAX_LISTED = 30


class PrivateChatUseCase:
    """Only reads: a command that changes a ticket needs the thread to know which one."""

    def __init__(self, tickets: TicketRepositoryInterface, people: PeopleDirectoryInterface) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            people: Team members.
        """
        self._tickets = tickets
        self._people = people

    def execute(self, text: str, writer: Person) -> str:
        """Return the answer to a private message.

        Args:
            text: The message.
            writer: Who sent it, as Telegram names them.

        Returns:
            Telegram HTML.
        """
        command = text.split(maxsplit=1)[0].split("@")[0].lower() if text.strip() else ""
        if command == "/open":
            return self._own_tickets(writer)
        return fa.TICKET_PRIVATE_HELP if command == "/help" else fa.TICKET_PRIVATE_START

    def _own_tickets(self, writer: Person) -> str:
        """List what waits for a person; nobody sees the tickets of others."""
        username = self._people.identify(writer).jira_username
        if not username:
            return fa.TICKET_PRIVATE_UNKNOWN
        own = [
            ticket
            for ticket in self._tickets.unresolved()
            if ticket.stage is not TicketStage.PENDING and same_user(responsible(ticket), username)
        ]
        if not own:
            return fa.TICKET_PRIVATE_NONE
        now = datetime.now(timezone.utc)
        lines = [fa.TICKET_REMINDER_DIRECT.format(count=len(own))]
        return "\n".join(lines + [ticket_line(ticket, now) for ticket in own[:MAX_LISTED]])
