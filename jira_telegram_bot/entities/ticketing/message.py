"""Telegram messages the ticketing service reads."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List
from typing import Optional

from pydantic import BaseModel
from pydantic import Field

from jira_telegram_bot.entities.ticketing.person import Person


class Attachment(BaseModel):
    """A file that is still on Telegram's servers."""

    file_id: str = Field(description="Telegram file id")
    filename: str = Field(description="Name the file gets in Jira")
    size: int = Field(default=0, description="Size in bytes, 0 when Telegram did not say")


class ChannelPost(BaseModel):
    """One post, or one album, published in a channel."""

    channel_id: int = Field(description="Channel id")
    message_ids: List[int] = Field(min_length=1, description="Message ids; an album has several")
    text: str = Field(default="", description="Text or caption")
    author: Person = Field(description="Who published it")
    attachments: List[Attachment] = Field(default_factory=list, description="Files of the post")
    sent_at: datetime = Field(description="When it was published")
    origins: List[str] = Field(
        default_factory=list,
        description="Where forwarded messages came from; empty for an original post",
    )

    @property
    def post_id(self) -> int:
        """Id that names the post: the first message of an album."""
        return min(self.message_ids)


class PostCopy(BaseModel):
    """The copy of a channel post that Telegram puts in the discussion group."""

    group_id: int = Field(description="Group id")
    message_id: int = Field(description="Message id of the copy in the group")
    channel_id: int = Field(description="Channel the post was published in")
    post_id: Optional[int] = Field(
        default=None,
        description="Message id in the channel; unknown when the post was itself a forward",
    )
    origin: Optional[str] = Field(default=None, description="First source of a post that was itself a forward")


class ThreadMessage(BaseModel):
    """A message somebody wrote under a ticket in the discussion group."""

    group_id: int = Field(description="Group id")
    message_id: int = Field(description="Message id in the group")
    root_ids: List[int] = Field(description="Group messages that may be the root of the thread")
    text: str = Field(default="", description="Text or caption")
    author: Person = Field(description="Who wrote it")
    anonymous: bool = Field(default=False, description="Sent as the group or a channel, not as a person")
    as_group: bool = Field(default=False, description="Sent as the group, which only its admins can do")
    mentioned: Optional[Person] = Field(default=None, description="First person mentioned in the text")
    attachments: List[Attachment] = Field(default_factory=list, description="Files of the message")
    sent_at: datetime = Field(description="When it was written")


class MessageSource(str, Enum):
    """Where a recorded message was written."""

    TELEGRAM = "telegram"
    JIRA = "jira"


class RecordedMessage(BaseModel):
    """A message kept as evidence for the two resolve steps."""

    source: MessageSource = Field(description="Where it was written")
    chat_id: int = Field(default=0, description="Group id; 0 for Jira")
    message_id: int = Field(description="Telegram message id or Jira comment id")
    jira_username: Optional[str] = Field(default=None, description="Author, when known in Jira")
    text: str = Field(description="What was written")
    sent_at: datetime = Field(description="When it was written")
    jira_comment_id: Optional[str] = Field(default=None, description="Jira comment mirroring it")
    pending_comment: Optional[str] = Field(default=None, description="Comment Jira has not taken yet")
    pending_files: List[Attachment] = Field(default_factory=list, description="Files that go with it")
