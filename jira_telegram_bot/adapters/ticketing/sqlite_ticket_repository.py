"""Ticket store in one SQLite file."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from datetime import timezone
from itertools import zip_longest
from pathlib import Path
from typing import Any
from typing import List
from typing import Optional
from typing import Sequence
from typing import Tuple

from jira_telegram_bot.entities.ticketing import PostCopy
from jira_telegram_bot.entities.ticketing import RecordedMessage
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    channel_id INTEGER NOT NULL,
    post_id INTEGER NOT NULL,
    issue_key TEXT UNIQUE,
    stage TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (channel_id, post_id)
);
CREATE TABLE IF NOT EXISTS posts (
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    post_id INTEGER NOT NULL,
    origin TEXT,
    PRIMARY KEY (channel_id, message_id)
);
CREATE TABLE IF NOT EXISTS forwards (
    group_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    channel_message_id INTEGER,
    origin TEXT,
    PRIMARY KEY (group_id, message_id)
);
CREATE INDEX IF NOT EXISTS forwards_by_post ON forwards (channel_id, channel_message_id);
CREATE TABLE IF NOT EXISTS messages (
    source TEXT NOT NULL,
    chat_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    post_id INTEGER NOT NULL,
    jira_username TEXT,
    sent_at REAL NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (source, chat_id, message_id)
);
CREATE INDEX IF NOT EXISTS messages_by_ticket ON messages (channel_id, post_id, sent_at);
CREATE TABLE IF NOT EXISTS answers (
    group_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    post_id INTEGER NOT NULL,
    PRIMARY KEY (group_id, message_id)
);
CREATE TABLE IF NOT EXISTS runs (channel_id INTEGER PRIMARY KEY, finished REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sync_state (id INTEGER PRIMARY KEY CHECK (id = 1), last_sync REAL NOT NULL);
"""


class SqliteTicketRepository(TicketRepositoryInterface):
    """Every key includes the chat: message ids repeat from one channel to the next."""

    def __init__(self, path: Path) -> None:
        """Open the file and create what is missing.

        Args:
            path: Database file; its folder is created if needed.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        """Close the file."""
        self._db.close()

    def add(self, ticket: Ticket) -> bool:
        """Store a new ticket; see the port."""
        post = ticket.post
        with self._db:
            taken = self._db.execute(
                f"SELECT 1 FROM posts WHERE channel_id = ? AND message_id IN ({_marks(post.message_ids)})",
                (post.channel_id, *post.message_ids),
            ).fetchone()
            if taken:
                return False
            self._db.executemany(
                "INSERT INTO posts VALUES (?, ?, ?, ?)",
                [
                    (post.channel_id, message_id, post.post_id, origin)
                    for message_id, origin in zip_longest(post.message_ids, post.origins)
                ],
            )
            self._db.executemany(
                "UPDATE forwards SET channel_message_id = ? "
                "WHERE channel_id = ? AND channel_message_id IS NULL AND origin = ?",
                [(post.post_id, post.channel_id, origin) for origin in set(post.origins)],
            )
            self._db.execute(
                "INSERT INTO tickets VALUES (?, ?, ?, ?, ?)",
                (post.channel_id, post.post_id, ticket.issue_key, ticket.stage.value, ticket.model_dump_json()),
            )
        return True

    def get(self, channel_id: int, post_id: int) -> Optional[Ticket]:
        """Return the ticket of a post; see the port."""
        return self._ticket(
            "SELECT t.data FROM tickets t JOIN posts p USING (channel_id, post_id) "
            "WHERE p.channel_id = ? AND p.message_id = ?",
            (channel_id, post_id),
        )

    def update(self, ticket: Ticket, **changes: Any) -> Ticket:
        """Apply changes to the stored ticket; see the port."""
        key = (ticket.post.channel_id, ticket.post.post_id)
        with self._db:
            stored = self.get(*key)
            if stored is None:
                raise KeyError(f"no ticket for post {key}")
            updated = Ticket.model_validate({**dict(stored), **changes})
            self._db.execute(
                "UPDATE tickets SET issue_key = ?, stage = ?, data = ? WHERE channel_id = ? AND post_id = ?",
                (updated.issue_key, updated.stage.value, updated.model_dump_json(), *key),
            )
        return updated

    def join_post(self, ticket: Ticket, message_id: int) -> bool:
        """Count another channel message to a ticket; see the port."""
        with self._db:
            added = self._db.execute(
                "INSERT OR IGNORE INTO posts VALUES (?, ?, ?, NULL)",
                (ticket.post.channel_id, message_id, ticket.post.post_id),
            )
        return added.rowcount == 1

    def last_run(self, channel_id: int) -> Optional[datetime]:
        """Return the last successful run; see the port."""
        row = self._db.execute("SELECT finished FROM runs WHERE channel_id = ?", (channel_id,)).fetchone()
        return datetime.fromtimestamp(row[0], timezone.utc) if row else None

    def set_last_run(self, channel_id: int, moment: datetime) -> None:
        """Remember a successful run; see the port."""
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO runs VALUES (?, ?)", (channel_id, moment.timestamp()))

    def by_issue(self, issue_key: str) -> Optional[Ticket]:
        """Return the ticket of an issue; see the port."""
        return self._ticket("SELECT data FROM tickets WHERE issue_key = ?", (issue_key,))

    def unresolved(self, channel_id: Optional[int] = None) -> List[Ticket]:
        """Return tickets that are not closed; see the port."""
        rows = self._db.execute(
            "SELECT data FROM tickets WHERE stage != ? AND (? IS NULL OR channel_id = ?)",
            (TicketStage.CLOSED.value, channel_id, channel_id),
        )
        tickets = [Ticket.model_validate_json(row[0]) for row in rows]
        return sorted(tickets, key=lambda ticket: ticket.stage_since)

    def link_copy(self, copy: PostCopy) -> Optional[Ticket]:
        """Remember a copy; see the port. A copy that is already linked stays as it is."""
        post_id = copy.post_id
        if post_id is None:
            row = self._db.execute(
                "SELECT message_id FROM posts WHERE channel_id = ? AND origin = ? ORDER BY message_id DESC",
                (copy.channel_id, copy.origin),
            ).fetchone()
            post_id = row[0] if row else None
        with self._db:
            self._db.execute(
                "INSERT INTO forwards VALUES (?, ?, ?, ?, ?) ON CONFLICT (group_id, message_id) DO UPDATE "
                "SET channel_message_id = COALESCE(channel_message_id, excluded.channel_message_id)",
                (copy.group_id, copy.message_id, copy.channel_id, post_id, copy.origin),
            )
        return self.by_thread(copy.group_id, [copy.message_id])

    def forward_of(self, channel_id: int, message_ids: Sequence[int]) -> Optional[Tuple[int, int]]:
        """Return the first forward of a post; see the port."""
        return self._db.execute(
            "SELECT group_id, message_id FROM forwards "
            f"WHERE channel_id = ? AND channel_message_id IN ({_marks(message_ids)}) ORDER BY message_id",
            (channel_id, *message_ids),
        ).fetchone()

    def by_thread(self, group_id: int, root_ids: Sequence[int]) -> Optional[Ticket]:
        """Return the ticket of a thread; see the port."""
        return self._ticket(
            "SELECT t.data FROM forwards f "
            "JOIN posts p ON p.channel_id = f.channel_id AND p.message_id = f.channel_message_id "
            "JOIN tickets t ON t.channel_id = p.channel_id AND t.post_id = p.post_id "
            f"WHERE f.group_id = ? AND f.message_id IN ({_marks(root_ids)})",
            (group_id, *root_ids),
        )

    def remember_answer(self, ticket: Ticket, message_id: int) -> None:
        """Remember a message of the bot; see the port."""
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO answers VALUES (?, ?, ?, ?)",
                (ticket.group_id, message_id, ticket.post.channel_id, ticket.post.post_id),
            )

    def by_message(self, group_id: int, message_id: int) -> Optional[Ticket]:
        """Return the ticket a group message is about; see the port."""
        found = self.by_thread(group_id, [message_id])
        if found:
            return found
        recorded = self.recorded(group_id, message_id)
        if recorded:
            return recorded[0]
        return self._ticket(
            "SELECT t.data FROM answers a JOIN tickets t USING (channel_id, post_id) "
            "WHERE a.group_id = ? AND a.message_id = ?",
            (group_id, message_id),
        )

    def record(self, ticket: Ticket, message: RecordedMessage) -> None:
        """Store a message; see the port."""
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    message.source.value,
                    message.chat_id,
                    message.message_id,
                    ticket.post.channel_id,
                    ticket.post.post_id,
                    message.jira_username.lower() if message.jira_username else None,
                    message.sent_at.timestamp(),
                    message.model_dump_json(),
                ),
            )

    def recorded(self, chat_id: int, message_id: int) -> Optional[Tuple[Ticket, RecordedMessage]]:
        """Return a recorded Telegram message; see the port."""
        row = self._db.execute(
            "SELECT channel_id, post_id, data FROM messages "
            "WHERE source = 'telegram' AND chat_id = ? AND message_id = ?",
            (chat_id, message_id),
        ).fetchone()
        ticket = self.get(row[0], row[1]) if row else None
        return (ticket, RecordedMessage.model_validate_json(row[2])) if ticket else None

    def pending_comments(self) -> List[Tuple[Ticket, RecordedMessage]]:
        """Return messages Jira has not taken yet; see the port."""
        rows = self._db.execute(
            "SELECT channel_id, post_id, data FROM messages "
            "WHERE json_extract(data, '$.pending_comment') IS NOT NULL ORDER BY sent_at",
        ).fetchall()
        return [(self.get(row[0], row[1]), RecordedMessage.model_validate_json(row[2])) for row in rows]

    def messages(self, ticket: Ticket, jira_username: Optional[str], since: datetime) -> List[RecordedMessage]:
        """Return messages after a moment; see the port."""
        author = jira_username.lower() if jira_username else None
        rows = self._db.execute(
            "SELECT data FROM messages WHERE channel_id = ? AND post_id = ? "
            "AND (? IS NULL OR jira_username = ?) AND sent_at > ? ORDER BY sent_at",
            (ticket.post.channel_id, ticket.post.post_id, author, author, since.timestamp()),
        )
        found = [RecordedMessage.model_validate_json(row[0]) for row in rows]
        return [message for message in found if message.text.strip()]

    def last_sync(self) -> Optional[datetime]:
        """Return the last sync; see the port."""
        row = self._db.execute("SELECT last_sync FROM sync_state").fetchone()
        return datetime.fromtimestamp(row[0], timezone.utc) if row else None

    def set_last_sync(self, moment: datetime) -> None:
        """Remember the last sync; see the port."""
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO sync_state VALUES (1, ?)", (moment.timestamp(),))

    def _ticket(self, query: str, parameters: Sequence[Any]) -> Optional[Ticket]:
        """Run a query for one ticket."""
        row = self._db.execute(query, tuple(parameters)).fetchone()
        return Ticket.model_validate_json(row[0]) if row else None


def _marks(values: Sequence[Any]) -> str:
    """Return as many SQL placeholders as there are values."""
    return ", ".join("?" * len(values))
