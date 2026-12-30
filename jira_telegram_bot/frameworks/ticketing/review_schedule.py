"""Runs the reminder of every channel on time, and again when it did not work."""

from __future__ import annotations

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from functools import partial
from typing import FrozenSet
from typing import Optional

from apscheduler.triggers.cron import CronTrigger

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.ticketing import TicketChannel
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.frameworks.scheduler.ap_scheduler_service import APSchedulerService
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.review_open_tickets_use_case import ReviewOpenTicketsUseCase
from jira_telegram_bot.use_cases.ticketing.review_open_tickets_use_case import RunResult

RETRY_AFTER = timedelta(minutes=15)
MAX_RETRIES = 4
MISSED_WITHIN = timedelta(hours=1)


class ReviewSchedule:
    """A failed run is repeated after 15 minutes, at most four times.

    The next regular run takes over from a waiting repeat, so the two never
    remind about the same thing.
    """

    def __init__(
        self,
        scheduler: APSchedulerService,
        routing: TicketRouting,
        tickets: TicketRepositoryInterface,
        review: ReviewOpenTicketsUseCase,
    ) -> None:
        """Keep the collaborators.

        Args:
            scheduler: Job scheduler.
            routing: Channels and their cron expressions.
            tickets: Remembers the last successful run.
            review: The run itself.
        """
        self._scheduler = scheduler
        self._routing = routing
        self._tickets = tickets
        self._review = review

    async def start(self) -> None:
        """Schedule every enabled channel, and catch up on a run missed while the bot was off."""
        for channel in self._routing.enabled:
            await self._scheduler.schedule_cron_job(
                partial(self.run, channel),
                channel.reminder_cron,
                f"ticketing-review-{channel.name}",
                timezone=self._routing.timezone,
            )
            LOGGER.info(f"Channel {channel.name} ({channel.chat_id}) feeds {channel.project_key}")
            if self._missed(channel, datetime.now(timezone.utc)):
                LOGGER.warning(f"{channel.name}: the last scheduled run was missed")
                await self._repeat(channel, timedelta(minutes=1), 1, remind=True)

    async def run(
        self,
        channel: TicketChannel,
        attempt: int = 0,
        remind: bool = True,
        delivered: FrozenSet[str] = frozenset(),
    ) -> None:
        """Run once and plan a repeat if anything failed.

        Args:
            channel: The channel.
            attempt: 0 for the regular run, else the number of the repeat.
            remind: False when the reminder of this hour is already sent.
            delivered: The part of it that earlier attempts have sent.
        """
        started = datetime.now(timezone.utc)
        if attempt == 0:
            self._scheduler.cancel(self._repeat_name(channel))
        try:
            result = await self._review.execute(channel, remind=remind, delivered=delivered)
        except Exception as error:
            LOGGER.error(f"{channel.name}: scheduled run failed: {error}", exc_info=True)
            result = RunResult(checked=False, reminded=not remind, delivered=delivered)
        if result.reminded:
            self._tickets.set_last_run(channel.chat_id, started)
        if result.checked and result.reminded:
            return
        if attempt == MAX_RETRIES:
            LOGGER.error(f"{channel.name}: still failing after {MAX_RETRIES} repeats; waiting for the next regular run")
            return
        await self._repeat(channel, RETRY_AFTER, attempt + 1, not result.reminded, result.delivered)

    async def _repeat(
        self,
        channel: TicketChannel,
        delay: timedelta,
        attempt: int,
        remind: bool,
        delivered: FrozenSet[str] = frozenset(),
    ) -> None:
        """Plan another attempt."""
        await self._scheduler.schedule_once(
            partial(self.run, channel, attempt=attempt, remind=remind, delivered=delivered),
            datetime.now(timezone.utc) + delay,
            self._repeat_name(channel),
        )

    def _missed(self, channel: TicketChannel, now: datetime) -> bool:
        """Return whether a run was due in the last hour and did not happen."""
        last = self._tickets.last_run(channel.chat_id)
        trigger = CronTrigger.from_crontab(channel.reminder_cron, timezone=self._routing.timezone)
        due: Optional[datetime] = trigger.get_next_fire_time(None, now - MISSED_WITHIN)
        return last is not None and due is not None and last < due <= now

    @staticmethod
    def _repeat_name(channel: TicketChannel) -> str:
        """Return the job name of a repeat."""
        return f"ticketing-repeat-{channel.name}"
