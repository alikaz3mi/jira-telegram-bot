"""Settings for daily task tracker."""
from typing import List
from typing import Optional

from pydantic_settings import BaseSettings


class DailyTaskTrackerSettings(BaseSettings):
    """Settings for daily task tracker."""

    ENABLED: bool = True
    CRON_SCHEDULE: str = "0 9 * * *"
    TIMEZONE: str = "Asia/Tehran"
    # Iran's weekend here is Friday only.
    EXCLUDE_WEEKENDS: bool = True
    EXCLUDE_HOLIDAYS: bool = True
    LOOKAHEAD_DAYS: int = 0
    REGRESSION_LOOKBACK_HOURS: int = 24

    # End-of-day summary of what is already registered in Jira.
    EVENING_ENABLED: bool = True
    EVENING_CRON_SCHEDULE: str = "0 16 * * *"
    WORKDAY_HOURS: float = 8.0
    # Matched against both the Jira and the Telegram username, case-insensitively.
    EVENING_EXCLUDE_USERS: List[str] = [
        "z_ghamari",
        "naeem_mohammadi",
        "naeem.mohammadi",
        "n_emamdadi",
        "emamdadi",
    ]
    EVENING_EXCLUDE_PREFIXES: List[str] = ["parschatai_support"]
    
    class Config:
        env_prefix = "DAILY_TASK_TRACKER_"
        case_sensitive = True
