"""A person as seen from Telegram and Jira."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel
from pydantic import Field


class Person(BaseModel):
    """Someone who posts, comments on or works on a ticket."""

    telegram_id: Optional[int] = Field(default=None, description="Numeric Telegram user id")
    telegram_username: Optional[str] = Field(default=None, description="Telegram handle without @")
    display_name: str = Field(default="", description="Name shown when no handle is known")
    jira_username: Optional[str] = Field(default=None, description="Jira username, when known")
