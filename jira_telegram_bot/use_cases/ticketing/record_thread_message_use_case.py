"""Mirrors what people write under a ticket to its Jira issue."""

from __future__ import annotations

from html import escape
from typing import Optional

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import MessageSource
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import RecordedMessage
from jira_telegram_bot.entities.ticketing import ThreadMessage
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.auto_assign_use_case import AutoAssignUseCase
from jira_telegram_bot.use_cases.ticketing.create_ticket_use_case import copy_attachments
from jira_telegram_bot.use_cases.ticketing.post_text import hide_passwords
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread

MIRROR_HEADER = "h6. Comment from"


class RecordThreadMessageUseCase:
    """Adds, and later edits, one Jira comment per Telegram message."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        tracker: IssueTrackerInterface,
        messenger: MessengerInterface,
        people: PeopleDirectoryInterface,
        thread: TicketThread,
        auto_assign: AutoAssignUseCase,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            tracker: Jira.
            messenger: Telegram, for files.
            people: Team members.
            thread: Thread writer.
            auto_assign: Gives the ticket to whoever is mentioned or answers.
            locks: One lock per ticket.
        """
        self._tickets = tickets
        self._tracker = tracker
        self._messenger = messenger
        self._people = people
        self._thread = thread
        self._auto_assign = auto_assign
        self._locks = locks

    async def execute(self, message: ThreadMessage) -> Optional[Ticket]:
        """Mirror a new message.

        Args:
            message: A message in a discussion group.

        Returns:
            Its ticket, or None when the thread is not about a ticket.
        """
        ticket = self._tickets.by_thread(message.group_id, message.root_ids)
        if ticket is None or not (message.text or message.attachments):
            return None
        if ticket.issue_key is None:
            LOGGER.warning(f"Message {message.message_id} came before the issue existed; not mirrored")
            await self._thread.say(
                ticket.model_copy(update={"group_id": message.group_id, "thread_id": message.message_id}),
                fa.TICKET_NOT_READY,
            )
            return ticket
        author = self._author(message)
        try:
            skipped = await copy_attachments(self._messenger, self._tracker, ticket.issue_key, message.attachments)
            body = self._body(message, author)
            comment_id = await self._tracker.add_comment(ticket.issue_key, body)
        except Exception as error:
            LOGGER.error(f"Message {message.message_id} not mirrored to {ticket.issue_key}: {error}")
            await self._thread.say(ticket, fa.TICKET_JIRA_FAILED)
            comment_id, skipped = None, []
        self._store(ticket, message, author, comment_id)
        if skipped:
            await self._thread.say(ticket, fa.TICKET_FILES_SKIPPED.format(files=escape("، ".join(skipped))))
        if not author.jira_username or message.anonymous:
            return ticket
        async with self._locks.of(ticket):
            current = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
            return await self._auto_assign.execute(current, message.text, author.jira_username, message.mentioned)

    async def edit(self, message: ThreadMessage) -> None:
        """Update the comment of an edited message.

        Args:
            message: The message as it reads now.
        """
        found = self._tickets.recorded(message.group_id, message.message_id)
        if found is None:
            return
        ticket, recorded = found
        author = self._author(message)
        self._store(ticket, message, author, recorded.jira_comment_id)
        if recorded.jira_comment_id and ticket.issue_key:
            await self._tracker.edit_comment(
                ticket.issue_key,
                recorded.jira_comment_id,
                self._body(message, author, edited=True),
            )

    def _author(self, message: ThreadMessage) -> Person:
        """Identify the author; an anonymous sender stays anonymous."""
        return message.author if message.anonymous else self._people.identify(message.author)

    def _store(self, ticket: Ticket, message: ThreadMessage, author: Person, comment_id: Optional[str]) -> None:
        """Keep the message as evidence for the resolve steps."""
        self._tickets.record(
            ticket,
            RecordedMessage(
                source=MessageSource.TELEGRAM,
                chat_id=message.group_id,
                message_id=message.message_id,
                jira_username=None if message.anonymous else author.jira_username,
                text=message.text,
                sent_at=message.sent_at,
                jira_comment_id=comment_id,
            ),
        )

    @staticmethod
    def _body(message: ThreadMessage, author: Person, edited: bool = False) -> str:
        """Render the comment. The header also marks it as the bot's own."""
        name = author.display_name or author.telegram_username or "Telegram user"
        writer = f"[~{author.jira_username}]" if author.jira_username else name
        header = f"{MIRROR_HEADER} {writer}{' (edited)' if edited else ''}:"
        files = "\n".join(f"[^{attachment.filename}]" for attachment in message.attachments)
        return "\n\n".join(part for part in (header, hide_passwords(message.text), files) if part)
