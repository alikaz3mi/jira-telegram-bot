"""Finds who really changed the status of an issue."""

from __future__ import annotations

import re
from datetime import datetime
from datetime import timedelta
from typing import Any
from typing import Optional

NOTE = re.compile(r"^h6\. Ticket bot:[^\[]*\[~([^\]]+)\]")
NOTE_DELAY = timedelta(minutes=5)
JIRA_TIME = "%Y-%m-%dT%H:%M:%S.%f%z"


def status_actor(issue: Any, entry: Any, ticket_bot: str) -> Optional[str]:
    """Return the Jira username of the person behind a status change.

    The ticket bot changes the status for people in Telegram, and right after
    that writes a comment naming them.

    Args:
        issue: A Jira issue with its comments.
        entry: The changelog entry with the status change.
        ticket_bot: Jira username of the ticket bot.

    Returns:
        The username, or None when the bot left no note.
    """
    author = getattr(getattr(entry, "author", None), "name", None)
    if not ticket_bot or author != ticket_bot:
        return author
    moved_at = datetime.strptime(entry.created, JIRA_TIME)
    comments = getattr(getattr(issue.fields, "comment", None), "comments", None) or []
    for comment in sorted(comments, key=lambda comment: comment.created):
        written_after = datetime.strptime(comment.created, JIRA_TIME) - moved_at
        if not timedelta(0) <= written_after <= NOTE_DELAY:
            continue
        note = NOTE.match((comment.body or "").lstrip())
        if note and getattr(getattr(comment, "author", None), "name", None) == ticket_bot:
            return note.group(1)
    return None
