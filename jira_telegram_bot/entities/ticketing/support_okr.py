"""Key results of the support tickets."""

from __future__ import annotations

from datetime import date
from datetime import datetime
from enum import Enum
from typing import List
from typing import Optional

from pydantic import BaseModel
from pydantic import Field
from pydantic import model_validator

from jira_telegram_bot.entities.status_change import StatusChange


class SupportMetric(str, Enum):
    """What a key result measures about a ticket."""

    RESPONSE = "response"
    FIX = "fix"
    CONFIRM = "confirm"
    LASTING = "lasting"


class Workday(BaseModel):
    """When the team works; Friday is always off."""

    start_hour: int = Field(default=9, ge=0, le=23, description="First working hour")
    end_hour: int = Field(default=18, ge=1, le=23, description="End of the working day")
    holidays: List[date] = Field(default_factory=list, description="Days off besides Fridays")


class SupportKeyResult(BaseModel):
    """One key result: the share of tickets that met a standard."""

    metric: SupportMetric = Field(description="What is measured")
    title: str = Field(description="Title in the report")
    within_hours: Optional[float] = Field(default=None, gt=0, description="Working hours allowed")
    target_percent: float = Field(ge=0, le=100, description="Lowest share that meets the target")
    owner: str = Field(description="Who answers for it")

    @model_validator(mode="after")
    def timed_metric_has_limit(self) -> "SupportKeyResult":
        """Check that a metric about speed says how fast.

        Returns:
            The key result itself.

        Raises:
            ValueError: If the limit is missing.
        """
        if self.metric is not SupportMetric.LASTING and self.within_hours is None:
            raise ValueError(f"key result {self.metric.value} needs within_hours")
        return self


class SupportOkr(BaseModel):
    """The objective of one side of a ticket."""

    team: str = Field(description="Who it belongs to")
    objective: str = Field(description="The objective")
    key_results: List[SupportKeyResult] = Field(min_length=1, description="Its key results")


class SupportOkrs(BaseModel):
    """The OKRs of the assignees and the reviewers, and the weekly report about them."""

    approved: bool = Field(default=False, description="Whether management has accepted the targets")
    report_chat_id: Optional[int] = Field(default=None, description="Group of the report; None switches it off")
    report_cron: str = Field(default="0 9 * * sat", description="Five-field cron expression; name the weekdays")
    period_start: date = Field(description="First day of the period")
    period_end: date = Field(description="Last day of the period")
    workday: Workday = Field(default_factory=Workday, description="Working hours")
    okrs: List[SupportOkr] = Field(min_length=1, description="One OKR for each side")

    @property
    def key_results(self) -> List[SupportKeyResult]:
        """The key results of every side."""
        return [result for okr in self.okrs for result in okr.key_results]


class TicketHistory(BaseModel):
    """What happened to one ticket, as far as the key results need it."""

    key: str = Field(description="Jira key")
    summary: str = Field(description="Issue summary")
    status: str = Field(description="Current status")
    created_at: datetime = Field(description="When the issue was created")
    moves: List[StatusChange] = Field(default_factory=list, description="Status changes, oldest first")
    fix_time_given_at: Optional[datetime] = Field(
        default=None,
        description="When the assignee first said by when it will be fixed",
    )
