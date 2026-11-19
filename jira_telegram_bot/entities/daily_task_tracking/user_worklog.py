"""One worklog a person has registered in Jira."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from pydantic import BaseModel

# Worklogs posted by the git tool start every comment line with this.
GIT_WORKLOG_MARKER = "[git]"


class UserWorklog(BaseModel):
    """A worklog with the comment, which tells git estimates from manual time."""

    issue_key: str
    issue_summary: str = ""
    hours: float
    comment: str = ""
    started_at: Optional[datetime] = None

    @property
    def is_git(self) -> bool:
        """Whether the git tool posted this worklog."""
        return (self.comment or "").lstrip().startswith(GIT_WORKLOG_MARKER)


def parse_worklog_started(value) -> Optional[datetime]:
    """Parse Jira's ``started`` stamp, e.g. ``2026-11-05T10:30:00.000+0330``.

    Args:
        value: The raw stamp, or an already parsed datetime

    Returns:
        A timezone-aware datetime, or None when it cannot be read.
    """
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    text = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", text)
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None
