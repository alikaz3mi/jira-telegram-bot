"""Channels and the Jira projects their posts go to."""

from __future__ import annotations

from collections import defaultdict
from typing import Dict
from typing import List
from typing import Optional

from pydantic import BaseModel
from pydantic import Field
from pydantic import field_validator
from pydantic import model_validator


class TicketChannel(BaseModel):
    """One Telegram channel whose posts become issues in one Jira project."""

    name: str = Field(description="Short unique name, used in logs and commands")
    chat_id: Optional[int] = Field(default=None, description="Telegram channel id, -100 prefix included")
    enabled: bool = Field(default=True, description="A disabled channel is ignored")
    project_key: str = Field(description="Jira project that receives the issues")
    board_id: Optional[int] = Field(
        default=None,
        description="Jira board whose active sprint receives the issues; None leaves them in the backlog",
    )
    label: Optional[str] = Field(
        default=None,
        description="Label that tells this channel apart; required when the project is shared",
    )
    reminder_cron: str = Field(
        default="0 9-18 * * sat,sun,mon,tue,wed,thu",
        description="Five-field cron expression of the reminder run; name the weekdays",
    )
    remind_after_hours: float = Field(
        default=1,
        ge=0,
        description="A ticket is included when whoever must act reported nothing for this long",
    )
    max_reminded: int = Field(default=15, ge=1, description="Most tickets listed in one reminder")
    default_assignee: Optional[str] = Field(default=None, description="Jira username new tickets are given to")
    fallback_reviewer: Optional[str] = Field(
        default=None,
        description="Jira username who confirms when the poster has no Jira account",
    )
    anonymous_admin: Optional[str] = Field(
        default=None,
        description="Jira username a message sent as the group itself stands for; only group admins can send one",
    )
    managers: List[str] = Field(
        default_factory=list,
        description="Jira usernames who may act for an absent assignee or poster",
    )

    @field_validator("label")
    @classmethod
    def label_has_no_spaces(cls, value: Optional[str]) -> Optional[str]:
        """Reject a label Jira would refuse.

        Args:
            value: The configured label.

        Returns:
            The label unchanged.

        Raises:
            ValueError: If the label contains whitespace.
        """
        if value is not None and (not value or any(char.isspace() for char in value)):
            raise ValueError("a Jira label cannot be empty or contain spaces")
        return value


class TicketRouting(BaseModel):
    """Every configured channel, checked as a set."""

    timezone: str = Field(default="Asia/Tehran", description="Timezone the cron expressions are read in")
    source_label: str = Field(default="telegram-issue", description="Label put on every ticket")
    team: Dict[str, List[str]] = Field(
        default_factory=dict,
        description="Technical team: Jira username to the names people write for them",
    )
    channels: List[TicketChannel] = Field(description="Configured channels")

    @model_validator(mode="after")
    def channels_are_distinct(self) -> "TicketRouting":
        """Check that no two channels can be confused with each other.

        Returns:
            The routing itself.

        Raises:
            ValueError: If a name or id repeats, also inside the team, an enabled channel has no id,
                or channels sharing a project lack distinct labels.
        """
        written = [name for names in self.team.values() for name in names]
        if len(written) != len(set(written)):
            raise ValueError("two team members are listed with the same name")
        names = [channel.name for channel in self.channels]
        if len(names) != len(set(names)):
            raise ValueError("channel names must be unique")
        missing = [channel.name for channel in self.enabled if channel.chat_id is None]
        if missing:
            raise ValueError(f"enabled channels without chat_id: {', '.join(missing)}")
        ids = [channel.chat_id for channel in self.enabled]
        if len(ids) != len(set(ids)):
            raise ValueError("two enabled channels have the same chat_id")
        by_project: Dict[str, List[TicketChannel]] = defaultdict(list)
        for channel in self.channels:
            by_project[channel.project_key].append(channel)
        for project_key, sharing in by_project.items():
            labels = [channel.label for channel in sharing]
            if len(sharing) > 1 and (None in labels or len(labels) != len(set(labels))):
                raise ValueError(f"channels sharing {project_key} each need their own label")
        return self

    @property
    def enabled(self) -> List[TicketChannel]:
        """Channels that are switched on."""
        return [channel for channel in self.channels if channel.enabled]

    def find(self, chat_id: int) -> Optional[TicketChannel]:
        """Return the enabled channel with this id.

        Args:
            chat_id: Telegram channel id.

        Returns:
            The channel, or None when it is not configured.
        """
        return next((channel for channel in self.enabled if channel.chat_id == chat_id), None)

    def labels_for(self, channel: TicketChannel) -> List[str]:
        """Return the labels every ticket of a channel carries.

        Args:
            channel: The channel.

        Returns:
            The source label, then the channel's own label if it has one.
        """
        return [self.source_label] + ([channel.label] if channel.label else [])
