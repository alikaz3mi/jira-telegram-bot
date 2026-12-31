"""Finds when the assignee of an issue said by when it will be fixed."""

from __future__ import annotations

from typing import Any
from typing import Optional


def fix_time_given_at(issue: Any, ticket_bot: str) -> Optional[str]:
    """Return when an issue first got a due date from its assignee.

    The ticket bot writes the time an assignee gives into the due date, so its
    changes count as theirs. A due date set by somebody else does not count.

    Args:
        issue: A Jira issue with its changelog and assignee.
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
            return entry.created
    return None
