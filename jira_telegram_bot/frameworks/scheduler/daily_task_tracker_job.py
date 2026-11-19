"""Scheduler job for daily task tracking using APSchedulerService."""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

from jira_telegram_bot import LOGGER
from jira_telegram_bot.frameworks.scheduler.ap_scheduler_service import (
    APSchedulerService,
)
from jira_telegram_bot.settings.daily_task_tracker_settings import (
    DailyTaskTrackerSettings,
)
from jira_telegram_bot.use_cases.daily_task_tracking.send_daily_task_reminders_use_case import (
    SendDailyTaskRemindersUseCase,
)
from jira_telegram_bot.use_cases.daily_task_tracking.send_evening_worklog_summary_use_case import (
    SendEveningWorklogSummaryUseCase,
)

# datetime.weekday() of Friday, Iran's weekend.
FRIDAY = 4


class DailyTaskTrackerJob:
    """Job for running daily task tracking on a schedule."""

    def __init__(
        self,
        send_daily_task_reminders_use_case: SendDailyTaskRemindersUseCase,
        settings: DailyTaskTrackerSettings,
        scheduler_service: APSchedulerService,
        send_evening_summary_use_case: Optional[SendEveningWorklogSummaryUseCase] = None,
    ):
        """Initialize the job.

        Args:
            send_daily_task_reminders_use_case: Use case for sending reminders
            settings: Daily task tracker settings
            scheduler_service: Scheduler service
            send_evening_summary_use_case: Use case for the end-of-day summary
        """
        self.send_reminders = send_daily_task_reminders_use_case
        self.send_evening_summary = send_evening_summary_use_case
        self.settings = settings
        self.scheduler = scheduler_service
        self.running = False

    async def start(self) -> None:
        """Start the scheduled job."""
        if not self.settings.ENABLED:
            LOGGER.info("Daily task tracker is disabled")
            return
        
        LOGGER.info(
            f"Starting daily task tracker with schedule: {self.settings.CRON_SCHEDULE}"
        )
        
        self.running = True
        
        try:
            await self.scheduler.schedule_cron_job(
                job_func=self._run_daily_check,
                cron_expression=self.settings.CRON_SCHEDULE,
                job_name="daily_task_tracker",
                timezone=self.settings.TIMEZONE,
            )
            
            if self.send_evening_summary and self.settings.EVENING_ENABLED:
                LOGGER.info(
                    "Scheduling evening worklog summary: "
                    f"{self.settings.EVENING_CRON_SCHEDULE}"
                )
                await self.scheduler.schedule_cron_job(
                    job_func=self._run_evening_summary,
                    cron_expression=self.settings.EVENING_CRON_SCHEDULE,
                    job_name="daily_evening_worklog_summary",
                    timezone=self.settings.TIMEZONE,
                )

            await self.scheduler.start_scheduler()
            
            LOGGER.info("Daily task tracker scheduler started successfully")
            
            while self.running:
                await asyncio.sleep(60)
                
        except Exception as e:
            LOGGER.error(f"Error in daily task tracker job: {e}")
            raise
        finally:
            await self.stop()

    async def stop(self) -> None:
        """Stop the scheduled job."""
        LOGGER.info("Stopping daily task tracker")
        self.running = False
        
        try:
            await self.scheduler.stop_scheduler()
        except Exception as e:
            LOGGER.error(f"Error stopping scheduler: {e}")

    async def _run_daily_check(self) -> None:
        """Run the daily task check."""
        try:
            if self._should_skip_today():
                LOGGER.info("Skipping daily check (weekend)")
                return

            LOGGER.info("Running daily task check")
            
            stats = await self.send_reminders.execute()
            
            LOGGER.info(f"Daily task check complete: {stats}")
            
        except Exception as e:
            LOGGER.error(f"Error running daily check: {e}")

    def _should_skip_today(self) -> bool:
        """Check if today should be skipped.

        Returns:
            True if today is Friday (Iran's weekend) in the configured
            timezone and weekends are excluded
        """
        today = datetime.now(ZoneInfo(self.settings.TIMEZONE))

        if self.settings.EXCLUDE_WEEKENDS:
            if today.weekday() == FRIDAY:
                return True

        return False

    async def _run_evening_summary(self) -> None:
        """Send the end-of-day summary of what Jira already holds."""
        try:
            if self._should_skip_today():
                LOGGER.info("Skipping evening summary (weekend)")
                return

            stats = await self.send_evening_summary.execute()

            LOGGER.info(f"Evening worklog summary complete: {stats}")

        except Exception as e:
            LOGGER.error(f"Error running evening summary: {e}")

    async def run_once(self, evening: bool = False) -> None:
        """Run the daily check, or the evening summary, once (for testing)."""
        if evening:
            LOGGER.info("Running evening worklog summary once")
            await self._run_evening_summary()
            return
        LOGGER.info("Running daily task check once")
        await self._run_daily_check()
