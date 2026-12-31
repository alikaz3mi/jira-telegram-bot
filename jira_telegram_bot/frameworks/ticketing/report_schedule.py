"""Sends the weekly key result report on time, and again when it did not work."""

from __future__ import annotations

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from functools import partial

from apscheduler.triggers.cron import CronTrigger

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.ticketing import SupportOkrs
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.frameworks.scheduler.ap_scheduler_service import APSchedulerService
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.support_okr_report_use_case import SupportOkrReportUseCase

RETRY_AFTER = timedelta(minutes=15)
MAX_RETRIES = 8
MISSED_WITHIN = timedelta(days=2)
RUN_ID = 0


class ReportSchedule:
    """Does nothing until a group is configured."""

    def __init__(
        self,
        scheduler: APSchedulerService,
        okrs: SupportOkrs,
        routing: TicketRouting,
        tickets: TicketRepositoryInterface,
        messenger: MessengerInterface,
        report: SupportOkrReportUseCase,
    ) -> None:
        """Keep the collaborators.

        Args:
            scheduler: Job scheduler.
            okrs: Names the group and the time.
            routing: Names the timezone.
            tickets: Remembers the last report under ``RUN_ID``, which no channel has.
            messenger: Sends it.
            report: Writes it.
        """
        self._scheduler = scheduler
        self._okrs = okrs
        self._routing = routing
        self._tickets = tickets
        self._messenger = messenger
        self._report = report

    async def start(self) -> None:
        """Schedule the report, and catch up on one missed while the bot was off."""
        if self._okrs.report_chat_id is None:
            LOGGER.info("The OKR report is off: report_chat_id is not set in config/support_okrs.yaml")
            return
        await self._scheduler.schedule_cron_job(
            self.run,
            self._okrs.report_cron,
            "ticketing-okr-report",
            timezone=self._routing.timezone,
        )
        LOGGER.info(f"The OKR report goes to {self._okrs.report_chat_id}, cron {self._okrs.report_cron}")
        if self._missed(datetime.now(timezone.utc)):
            LOGGER.warning("The last OKR report was missed")
            await self._repeat(timedelta(minutes=1), 1)

    async def run(self, attempt: int = 0) -> None:
        """Send the report once and plan a repeat if that failed.

        Args:
            attempt: 0 for the regular run, else the number of the repeat.
        """
        started = datetime.now(timezone.utc)
        try:
            sent = await self._messenger.send(self._okrs.report_chat_id, await self._report.execute(started))
        except Exception as error:
            LOGGER.error(f"The OKR report failed: {error}", exc_info=True)
            sent = None
        if sent is not None:
            self._tickets.set_last_run(RUN_ID, started)
        elif attempt == MAX_RETRIES:
            LOGGER.error(f"The OKR report still fails after {MAX_RETRIES} repeats; waiting for the next week")
        else:
            await self._repeat(RETRY_AFTER, attempt + 1)

    async def _repeat(self, delay: timedelta, attempt: int) -> None:
        """Plan another attempt."""
        await self._scheduler.schedule_once(
            partial(self.run, attempt),
            datetime.now(timezone.utc) + delay,
            "ticketing-okr-report-repeat",
        )

    def _missed(self, now: datetime) -> bool:
        """Return whether a report was due in the last two days and did not go out."""
        last = self._tickets.last_run(RUN_ID)
        trigger = CronTrigger.from_crontab(self._okrs.report_cron, timezone=self._routing.timezone)
        due = trigger.get_next_fire_time(None, now - MISSED_WITHIN)
        return last is not None and due is not None and last < due <= now
