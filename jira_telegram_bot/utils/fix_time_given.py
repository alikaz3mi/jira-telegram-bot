"""Finds when the assignee of an issue said by when it will be fixed."""

from __future__ import annotations

import re
from datetime import datetime
from datetime import timedelta
from typing import Any
from typing import Optional

NOTE = "h6. Ticket bot: fix time given at {moment}"
WRITTEN = re.compile(r"^h6\. Ticket bot: fix time given at (\S+)")
SAME_UPDATE = timedelta(minutes=1)
JIRA_TIME = "%Y-%m-%dT%H:%M:%S.%f%z"


def fix_time_note(written_at: datetime) -> str:
    """Return the comment that keeps when a fix time was given.

    Jira only knows when the due date arrived, which is later than the message
    and much later after an outage.

    Args:
        written_at: When the assignee wrote it, with a timezone.

    Returns:
        The comment.
    """
    return NOTE.format(moment=written_at.strftime("%Y-%m-%dT%H:%M:%S.000%z"))


def _written_at(issue: Any, entry: Any, ticket_bot: str) -> str:
    """Return the time in the bot's note of the same update, else the time of the update."""
    updated_at = datetime.strptime(entry.created, JIRA_TIME)
    comments = getattr(getattr(issue.fields, "comment", None), "comments", None) or []
    for comment in comments:
        note = WRITTEN.match((comment.body or "").lstrip())
        if note is None or getattr(getattr(comment, "author", None), "name", None) != ticket_bot:
            continue
        if abs(datetime.strptime(comment.created, JIRA_TIME) - updated_at) <= SAME_UPDATE:
            return note.group(1)
    return entry.created


def fix_time_given_at(issue: Any, ticket_bot: str) -> Optional[str]:
    """Return when the assignee of an issue first gave a time for the fix.

    The ticket bot writes the time an assignee gives into the due date, so its
    changes count as theirs, from the moment the message was written. A due date set by somebody else does not count.

    Args:
        issue: A Jira issue with its changelog, comments and assignee.
        ticket_bot: Jira username of the ticket bot.

    Returns:
        The moment as Jira writes it, or None when no time was given.
    """
    entries = sorted(issue.changelog.histories, key=lambda entry: entry.created)
    handovers = [item for entry in entries for item in entry.items if item.field == "assignee"]
    if handovers:
        assignee = getattr(handovers[0], "from", None)
    else:
        assignee = getattr(getattr(issue.fields, "assignee", None), "key", None)
    for entry in entries:
        for item in entry.items:
            if item.field == "assignee":
                assignee = getattr(item, "to", None)
        author = getattr(entry, "author", None)
        by_bot = bool(ticket_bot) and getattr(author, "name", None) == ticket_bot
        by_assignee = assignee is not None and getattr(author, "key", None) == assignee
        if (by_bot or by_assignee) and any(
            item.field == "duedate" and getattr(item, "to", None) for item in entry.items
        ):
            return _written_at(issue, entry, ticket_bot) if by_bot else entry.created
    return None
