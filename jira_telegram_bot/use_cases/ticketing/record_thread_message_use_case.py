"""Mirrors what people write under a ticket to its Jira issue."""

from __future__ import annotations

from html import escape
from typing import List
from typing import Optional

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Attachment
from jira_telegram_bot.entities.ticketing import MessageSource
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import RecordedMessage
from jira_telegram_bot.entities.ticketing import ThreadMessage
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TrackerUnavailable
from jira_telegram_bot.use_cases.ticketing.auto_assign_use_case import AutoAssignUseCase
from jira_telegram_bot.use_cases.ticketing.create_ticket_use_case import MAX_DOWNLOAD_BYTES
from jira_telegram_bot.use_cases.ticketing.create_ticket_use_case import copy_attachments
from jira_telegram_bot.use_cases.ticketing.estimate_use_case import EstimateUseCase
from jira_telegram_bot.use_cases.ticketing.follow_questions_use_case import FollowQuestionsUseCase
from jira_telegram_bot.use_cases.ticketing.hear_resolution_use_case import HearResolutionUseCase
from jira_telegram_bot.use_cases.ticketing.judge_conversation_use_case import JudgeConversationUseCase
from jira_telegram_bot.use_cases.ticketing.message_author import MessageAuthor
from jira_telegram_bot.use_cases.ticketing.post_text import hide_passwords
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_permissions import same_user
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread

MIRROR_HEADER = "h6. Comment from"


class RecordThreadMessageUseCase:
    """Adds, and later edits, one Jira comment per Telegram message."""

    def __init__(
        self,
        tickets: TicketRepositoryInterface,
        tracker: IssueTrackerInterface,
        messenger: MessengerInterface,
        authors: MessageAuthor,
        thread: TicketThread,
        auto_assign: AutoAssignUseCase,
        estimate: EstimateUseCase,
        questions: FollowQuestionsUseCase,
        resolution: HearResolutionUseCase,
        judge: JudgeConversationUseCase,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            tickets: Ticket store.
            tracker: Jira.
            messenger: Telegram, for files.
            authors: Finds out who wrote a message.
            thread: Thread writer.
            auto_assign: Gives the ticket to whoever is mentioned or answers.
            estimate: Notices when the assignee promises a time.
            questions: Notices when the assignee needs an answer.
            resolution: Notices «حل شد» and a thumbs up.
            judge: Reads whether a longer message says the same.
            locks: One lock per ticket.
        """
        self._tickets = tickets
        self._tracker = tracker
        self._messenger = messenger
        self._authors = authors
        self._thread = thread
        self._auto_assign = auto_assign
        self._estimate = estimate
        self._questions = questions
        self._resolution = resolution
        self._judge = judge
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
        await self._mirror(ticket, message)
        return ticket

    async def reply_in_channel(self, message: ThreadMessage) -> bool:
        """Mirror a channel post that replies to the post of a ticket.

        Args:
            message: The reply; its group is the channel.

        Returns:
            Whether it belongs to a ticket. If not, it is a post of its own.
        """
        found = (self._tickets.get(message.group_id, root) for root in message.root_ids)
        ticket = next((ticket for ticket in found if ticket), None)
        if ticket is None:
            return False
        if self._tickets.join_post(ticket, message.message_id):
            LOGGER.info(f"Channel post {message.message_id} is a reply about {ticket.issue_key}")
            await self._mirror(ticket, message)
        return True

    async def _mirror(self, ticket: Ticket, message: ThreadMessage) -> None:
        """Act on what a message says, then add it to the issue.

        In this order, because the writer waits for the reaction and a slow
        Jira may take half a minute to accept the comment.
        """
        author = self._authors.of(message, ticket)
        if ticket.issue_key is None:
            self._store(ticket, message, author, None, self._body(message, author), message.attachments)
            return
        try:
            await self._react(ticket, message, author)
        finally:
            await self._comment(ticket, message, author)
        async with self._locks.of(ticket):
            current = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
            if any(same_user(author.jira_username, name) for name in (current.assignee, current.reviewer)):
                current = await self._judge.execute(current)
            await self._questions.execute(current)

    async def _react(self, ticket: Ticket, message: ThreadMessage, author: Person) -> None:
        """Take an owner, a promised time or a resolve step from a message of a known person."""
        writer = author.jira_username
        if not writer:
            return
        async with self._locks.of(ticket):
            current = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
            owner = current.assignee
            current = await self._auto_assign.execute(current, message.text, writer, message.mentioned)
            await self._estimate.execute(current, message.text, writer, message.sent_at)
            current = self._tickets.get(ticket.post.channel_id, ticket.post.post_id)
            await self._resolution.execute(
                current,
                author,
                message.text,
                message.sent_at,
                just_assigned=not same_user(owner, current.assignee),
            )

    async def _comment(self, ticket: Ticket, message: ThreadMessage, author: Person) -> None:
        """Add a message to the issue, or keep it for later when Jira is down."""
        body: Optional[str] = self._body(message, author)
        pending: List[Attachment] = []
        try:
            skipped = await copy_attachments(self._messenger, self._tracker, ticket.issue_key, message.attachments)
            comment_id = await self._tracker.add_comment(ticket.issue_key, body)
        except TrackerUnavailable as error:
            LOGGER.warning(f"Message {message.message_id} is mirrored to {ticket.issue_key} later: {error}")
            pending = [file for file in message.attachments if file.filename in skipped and file.size <= MAX_DOWNLOAD_BYTES]
            comment_id, skipped = None, []
        except Exception as error:
            LOGGER.error(f"Message {message.message_id} not mirrored to {ticket.issue_key}: {error}")
            await self._thread.say(ticket, fa.TICKET_JIRA_FAILED)
            comment_id, skipped, body = None, [], None
        self._store(ticket, message, author, comment_id, None if comment_id else body, pending)
        if skipped:
            await self._thread.say(ticket, fa.TICKET_FILES_SKIPPED.format(files=escape("، ".join(skipped))))

    async def edit(self, message: ThreadMessage) -> bool:
        """Update the comment of an edited message.

        Args:
            message: The message as it reads now.

        Returns:
            Whether the message is known.
        """
        found = self._tickets.recorded(message.group_id, message.message_id)
        if found is None:
            return False
        ticket, recorded = found
        author = self._authors.of(message, ticket)
        pending = self._body(message, author) if recorded.pending_comment else None
        self._store(ticket, message, author, recorded.jira_comment_id, pending, recorded.pending_files)
        if recorded.jira_comment_id and ticket.issue_key:
            await self._tracker.edit_comment(
                ticket.issue_key,
                recorded.jira_comment_id,
                self._body(message, author, edited=True),
            )
        return True

    async def retry_pending(self) -> None:
        """Send the comments Jira did not take.

        Raises:
            TrackerUnavailable: If Jira is still down. A comment it refuses
                for good is dropped, or it would hold up everything behind it.
        """
        for ticket, message in self._tickets.pending_comments():
            if ticket.issue_key is None:
                continue
            comment_id = None
            try:
                comment_id = await self._send_pending(ticket, message)
                LOGGER.info(f"Message {message.message_id} reached {ticket.issue_key}")
            except TrackerUnavailable:
                raise
            except Exception as error:
                LOGGER.error(f"Message {message.message_id} is not accepted by {ticket.issue_key}: {error}")
                await self._thread.say(ticket, fa.TICKET_JIRA_FAILED)
            done = {"jira_comment_id": comment_id, "pending_comment": None, "pending_files": []}
            self._tickets.record(ticket, message.model_copy(update=done))

    async def _send_pending(self, ticket: Ticket, message: RecordedMessage) -> str:
        """Add one waiting comment, unless Jira took it and only the answer was lost."""
        issue = await self._tracker.get(ticket.issue_key)
        wanted = _squeezed(message.pending_comment)
        for comment in issue.comments:
            if _squeezed(comment.body) == wanted:
                return str(comment.comment_id)
        skipped = await copy_attachments(self._messenger, self._tracker, ticket.issue_key, message.pending_files)
        comment_id = await self._tracker.add_comment(ticket.issue_key, message.pending_comment)
        if skipped:
            await self._thread.say(ticket, fa.TICKET_FILES_SKIPPED.format(files=escape("، ".join(skipped))))
        return comment_id

    def _store(
        self,
        ticket: Ticket,
        message: ThreadMessage,
        author: Person,
        comment_id: Optional[str],
        pending_comment: Optional[str],
        pending_files: List[Attachment],
    ) -> None:
        """Keep the message as evidence for the resolve steps, and what Jira still has to take."""
        self._tickets.record(
            ticket,
            RecordedMessage(
                source=MessageSource.TELEGRAM,
                chat_id=message.group_id,
                message_id=message.message_id,
                jira_username=author.jira_username,
                text=message.text,
                sent_at=message.sent_at,
                jira_comment_id=comment_id,
                pending_comment=pending_comment,
                pending_files=pending_files,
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


def _squeezed(text: Optional[str]) -> str:
    """Drop whitespace differences, which Jira does not preserve."""
    return " ".join((text or "").split())
