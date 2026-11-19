"""Use case for the end-of-day summary of what Jira already holds."""
from __future__ import annotations

from datetime import date
from datetime import datetime
from html import escape
from typing import Dict
from typing import List
from typing import Optional
from typing import Sequence
from zoneinfo import ZoneInfo

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages
from jira_telegram_bot.entities.daily_task_tracking.user_worklog import UserWorklog
from jira_telegram_bot.use_cases.interfaces.task_manager_repository_interface import (
    TaskManagerRepositoryInterface,
)
from jira_telegram_bot.use_cases.interfaces.telegram_notifier_interface import (
    TelegramNotifierInterface,
)
from jira_telegram_bot.use_cases.interfaces.user_config_interface import (
    UserConfigInterface,
)


class SendEveningWorklogSummaryUseCase:
    """Tells each developer what is registered for today and what is missing.

    Worklogs the git tool posted are a floor: commits prove some of the day,
    not all of it. The message shows that floor next to manual time and asks
    for the rest, which the existing free-text and voice report flow turns
    into worklogs.
    """

    def __init__(
        self,
        user_config_repository: UserConfigInterface,
        task_manager_repository: TaskManagerRepositoryInterface,
        telegram_notifier: TelegramNotifierInterface,
        workday_hours: float = 8.0,
        timezone: str = "Asia/Tehran",
        exclude_users: Sequence[str] = (),
        exclude_prefixes: Sequence[str] = (),
        base_url: str = "",
    ):
        """Initialize the use case.

        Args:
            user_config_repository: Who the bot knows
            task_manager_repository: Where worklogs are read from
            telegram_notifier: Sends the messages
            workday_hours: What a full day adds up to
            timezone: Decides which day "today" is
            exclude_users: Jira or Telegram usernames never to message
            exclude_prefixes: Username prefixes never to message (service accounts)
            base_url: Jira base URL, used to link issues
        """
        self.user_config_repository = user_config_repository
        self.task_manager_repository = task_manager_repository
        self.telegram_notifier = telegram_notifier
        self.workday_hours = workday_hours
        self.timezone = timezone
        self.exclude_users = {name.strip().lower() for name in exclude_users}
        self.exclude_prefixes = tuple(p.strip().lower() for p in exclude_prefixes)
        self.base_url = (base_url or "").rstrip("/")

    async def execute(self, day: Optional[date] = None) -> Dict[str, int]:
        """Send the summary to every recipient.

        Args:
            day: The day to summarise, today in the configured timezone by default

        Returns:
            Statistics dictionary with counts
        """
        day = day or datetime.now(ZoneInfo(self.timezone)).date()
        stats = {"recipients": 0, "summaries_sent": 0, "errors": 0}

        for jira_username, chat_id in self.recipients():
            stats["recipients"] += 1
            try:
                worklogs = await self.task_manager_repository.get_user_worklogs_for_day(
                    jira_username, day, self.timezone,
                )
                sent = await self.telegram_notifier._send_message(
                    chat_id, self.render(worklogs, day),
                )
                if sent is False:
                    stats["errors"] += 1
                else:
                    stats["summaries_sent"] += 1
            except Exception as exc:
                # Jira failing must not read as "nothing logged", so the
                # person is skipped rather than sent a wrong summary.
                LOGGER.error(f"Evening summary failed for {jira_username}: {exc}")
                stats["errors"] += 1

        LOGGER.info(f"Evening worklog summaries complete: {stats}")
        return stats

    def recipients(self) -> List[tuple]:
        """Who gets the summary.

        Returns:
            ``(jira_username, chat_id)`` pairs: people with a chat id, once
            per chat id, minus excluded and service accounts.
        """
        configs = self.user_config_repository.get_all_user_configs()
        # Aliases ("...Bot" entries pointing at a real person) sort last, so
        # the real entry wins the chat id.
        ordered = sorted(
            configs.items(), key=lambda item: item[0].lower().endswith("bot"),
        )

        seen_chats = set()
        found = []
        for telegram_username, config in ordered:
            if not config.jira_username or not config.telegram_user_chat_id:
                continue
            if self._is_excluded(config.jira_username, telegram_username,
                                 config.telegram_username):
                continue
            if config.telegram_user_chat_id in seen_chats:
                continue
            seen_chats.add(config.telegram_user_chat_id)
            found.append((config.jira_username, config.telegram_user_chat_id))
        return found

    def _is_excluded(self, *names: Optional[str]) -> bool:
        for name in names:
            lowered = (name or "").strip().lower()
            if not lowered:
                continue
            if lowered in self.exclude_users or lowered.startswith(self.exclude_prefixes):
                return True
        return False

    def render(self, worklogs: Sequence[UserWorklog], day: date) -> str:
        """Render the summary as Telegram HTML.

        Args:
            worklogs: What the person registered for the day
            day: The day summarised

        Returns:
            The message text.
        """
        text = persian_messages.EVENING_SUMMARY_HEADER.format(date=day.isoformat())

        per_issue: Dict[str, dict] = {}
        for worklog in worklogs:
            row = per_issue.setdefault(
                worklog.issue_key,
                {"summary": worklog.issue_summary, "git": 0.0, "manual": 0.0},
            )
            row["git" if worklog.is_git else "manual"] += worklog.hours

        git = sum(row["git"] for row in per_issue.values())
        manual = sum(row["manual"] for row in per_issue.values())
        total = git + manual

        if not per_issue:
            text += persian_messages.EVENING_SUMMARY_NOTHING
        for key, row in per_issue.items():
            if row["git"] and row["manual"]:
                source = persian_messages.EVENING_SOURCE_BOTH
            elif row["git"]:
                source = persian_messages.EVENING_SOURCE_GIT
            else:
                source = persian_messages.EVENING_SOURCE_MANUAL
            title = f" {escape(row['summary'][:60])}" if row["summary"] else ""
            text += persian_messages.EVENING_SUMMARY_LINE.format(
                issue=self._issue_link(key),
                title=title,
                hours=self._hours(row["git"] + row["manual"]),
                source=source,
            )

        text += persian_messages.EVENING_SUMMARY_TOTALS.format(
            total=self._hours(total),
            target=self._hours(self.workday_hours),
            git=self._hours(git),
            manual=self._hours(manual),
        )
        missing = self.workday_hours - total
        if missing > 0.05:
            text += persian_messages.EVENING_SUMMARY_MISSING.format(
                missing=self._hours(missing),
            )
        else:
            text += persian_messages.EVENING_SUMMARY_COMPLETE
        return text + persian_messages.EVENING_SUMMARY_INVITE

    def _issue_link(self, issue_key: str) -> str:
        if not self.base_url:
            return issue_key
        return f'<a href="{self.base_url}/browse/{issue_key}">{issue_key}</a>'

    @staticmethod
    def _hours(hours: float) -> str:
        """Render hours with at most two decimals and no trailing zeros."""
        return f"{hours:.2f}".rstrip("0").rstrip(".") or "0"
