"""A ticket: one channel post, one Jira issue and one discussion thread."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List
from typing import Optional

from pydantic import BaseModel
from pydantic import Field

from jira_telegram_bot.entities.ticketing.message import ChannelPost


class TicketStage(str, Enum):
    """Where a ticket stands in the two-step resolve."""

    PENDING = "pending"
    OPEN = "open"
    REVIEW = "review"
    CLOSED = "closed"


class Ticket(BaseModel):
    """What the service remembers about one ticket."""

    post: ChannelPost = Field(description="The channel post it came from")
    issue_key: Optional[str] = Field(default=None, description="Jira key; None until the issue exists")
    summary: str = Field(default="", description="Issue summary")
    issue_type: str = Field(default="", description="Jira issue type")
    status: str = Field(default="", description="Last known Jira status")
    stage: TicketStage = Field(default=TicketStage.PENDING, description="Stage derived from the status")
    stage_since: datetime = Field(description="When the stage was entered")
    assignee: Optional[str] = Field(default=None, description="Jira username of the assignee")
    pending_assignee: Optional[str] = Field(default=None, description="Assignee Jira has not taken yet")
    reviewer: Optional[str] = Field(default=None, description="Jira username who confirms the fix")
    due_date: Optional[str] = Field(default=None, description="Due date, YYYY-MM-DD")
    pending_due_date: Optional[str] = Field(default=None, description="Due date Jira has not taken yet")
    sprint_pending: bool = Field(default=False, description="Whether the issue still has to join the active sprint")
    root_cause: Optional[str] = Field(default=None, description="Reason chosen by the assignee")
    group_id: Optional[int] = Field(default=None, description="Discussion group id")
    thread_id: Optional[int] = Field(default=None, description="Root message of the thread in the group")
    text_message_id: Optional[int] = Field(
        default=None,
        description="Message of the album that carries the text now, when it is not the first",
    )
    announced: bool = Field(default=False, description="Whether the thread was told about the issue")
    fix_claimed_at: Optional[datetime] = Field(
        default=None,
        description="When the assignee said it is fixed; the poster's answer counts from here",
    )
    confirmed_at: Optional[datetime] = Field(
        default=None,
        description="When the poster said it is solved; closing then waits only for the reason",
    )
    waiting_since: Optional[datetime] = Field(
        default=None,
        description="When the assignee asked for something the poster has not answered yet",
    )
    waiting_checked: Optional[datetime] = Field(
        default=None,
        description="Newest message of the assignee already judged for that",
    )
    estimate_at: Optional[datetime] = Field(default=None, description="When the assignee expects to be done")
    estimate_given_at: Optional[datetime] = Field(default=None, description="When the assignee wrote that time")
    estimate_notified: bool = Field(default=False, description="Whether the assignee was told that time has come")
    reason_asked: bool = Field(default=False, description="Whether the reason was asked in this stage")
    checked_until: Optional[datetime] = Field(
        default=None,
        description="Newest evidence the decision model has already judged",
    )
    last_comment_id: int = Field(default=0, description="Newest Jira comment already mirrored")
    rejected: int = Field(default=0, description="Times Jira refused to create the issue")


class IssueDraft(BaseModel):
    """An issue about to be created."""

    project_key: str = Field(description="Jira project")
    issue_type: str = Field(description="Bug or Task")
    summary: str = Field(description="One-line summary")
    description: str = Field(description="Description in Jira markup")
    labels: List[str] = Field(description="Labels")
    reporter: Optional[str] = Field(default=None, description="Jira username of the poster")
    assignee: Optional[str] = Field(default=None, description="Jira username of the first assignee")
    source_link: str = Field(description="Link to the channel post; identifies the ticket")
    posted_at: datetime = Field(description="When the post was published")


class IssueComment(BaseModel):
    """A comment on an issue."""

    comment_id: int = Field(description="Jira comment id")
    author: str = Field(description="Jira username of the author")
    author_name: str = Field(description="Display name of the author")
    body: str = Field(description="Comment text")
    created_at: datetime = Field(description="When it was written")


class IssueSnapshot(BaseModel):
    """The parts of an issue the service follows."""

    key: str = Field(description="Issue key")
    summary: str = Field(description="Summary")
    issue_type: str = Field(description="Jira issue type")
    status: str = Field(description="Status name")
    done: bool = Field(description="Whether the status belongs to Jira's done category")
    assignee: Optional[str] = Field(default=None, description="Jira username of the assignee")
    due_date: Optional[str] = Field(default=None, description="Due date, YYYY-MM-DD")
    root_cause: Optional[str] = Field(default=None, description="Selected root cause")
    comments: List[IssueComment] = Field(default_factory=list, description="Comments, oldest first")
