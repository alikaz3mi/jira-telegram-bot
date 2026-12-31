"""Port to the ticket store."""

from __future__ import annotations

from abc import ABC
from abc import abstractmethod
from datetime import datetime
from typing import Any
from typing import List
from typing import Optional
from typing import Sequence
from typing import Tuple

from jira_telegram_bot.entities.ticketing import PostCopy
from jira_telegram_bot.entities.ticketing import RecordedMessage
from jira_telegram_bot.entities.ticketing import Ticket


class TicketRepositoryInterface(ABC):
    """Stores tickets. Messages are always addressed by chat and id together."""

    @abstractmethod
    def add(self, ticket: Ticket) -> bool:
        """Store a new ticket; returns False when the post already has one."""

    @abstractmethod
    def get(self, channel_id: int, post_id: int) -> Optional[Ticket]:
        """Return the ticket of a post; any message of an album finds it."""

    @abstractmethod
    def join_post(self, ticket: Ticket, message_id: int) -> bool:
        """Count another channel message to a ticket, so its thread leads there too.

        Returns False when the message already belongs to a ticket.
        """

    @abstractmethod
    def last_run(self, channel_id: int) -> Optional[datetime]:
        """Return when the scheduled run of a channel last succeeded."""

    @abstractmethod
    def set_last_run(self, channel_id: int, moment: datetime) -> None:
        """Remember a successful scheduled run."""

    @abstractmethod
    def update(self, ticket: Ticket, **changes: Any) -> Ticket:
        """Apply changes to the stored ticket atomically and return the result."""

    @abstractmethod
    def by_issue(self, issue_key: str) -> Optional[Ticket]:
        """Return the ticket of an issue."""

    @abstractmethod
    def unresolved(self, channel_id: Optional[int] = None) -> List[Ticket]:
        """Return tickets that are not closed, oldest first."""

    @abstractmethod
    def link_copy(self, copy: PostCopy) -> Optional[Ticket]:
        """Remember the group copy of a post and return its ticket, if there is one yet.

        A copy without a post id is matched by its origin, now or when the post is added.
        """

    @abstractmethod
    def forward_of(self, channel_id: int, message_ids: Sequence[int]) -> Optional[Tuple[int, int]]:
        """Return group id and message id of the first forward of a post."""

    @abstractmethod
    def by_thread(self, group_id: int, root_ids: Sequence[int]) -> Optional[Ticket]:
        """Return the ticket whose thread starts at one of the group messages."""

    @abstractmethod
    def remember_answer(self, ticket: Ticket, message_id: int) -> None:
        """Remember a message of the bot itself in the thread of a ticket."""

    @abstractmethod
    def by_message(self, group_id: int, message_id: int) -> Optional[Ticket]:
        """Return the ticket a group message is about: its post, a message under it or an answer of the bot."""

    @abstractmethod
    def record(self, ticket: Ticket, message: RecordedMessage) -> None:
        """Store or replace a message written about a ticket."""

    @abstractmethod
    def recorded(self, chat_id: int, message_id: int) -> Optional[Tuple[Ticket, RecordedMessage]]:
        """Return a recorded Telegram message and its ticket."""

    @abstractmethod
    def pending_comments(self) -> List[Tuple[Ticket, RecordedMessage]]:
        """Return messages whose comment Jira has not taken yet, oldest first."""

    @abstractmethod
    def messages(self, ticket: Ticket, jira_username: Optional[str], since: datetime) -> List[RecordedMessage]:
        """Return what one person, or everybody for None, wrote since a moment, oldest first."""

    @abstractmethod
    def last_sync(self) -> Optional[datetime]:
        """Return when Jira was last read successfully."""

    @abstractmethod
    def set_last_sync(self, moment: datetime) -> None:
        """Remember when Jira was read successfully."""
