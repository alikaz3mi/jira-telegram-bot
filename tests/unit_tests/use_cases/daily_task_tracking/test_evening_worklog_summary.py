"""The 16:00 summary of what Jira already holds for each developer.

The git tool's worklogs are a floor, not the day, so the message shows them
next to manual time and what is still missing, and goes only to real people.
"""
import asyncio
import unittest
from datetime import date
from datetime import datetime
from datetime import timezone
from unittest.mock import AsyncMock
from unittest.mock import Mock

from jira_telegram_bot.entities.daily_task_tracking.user_worklog import (
    UserWorklog,
    parse_worklog_started,
)
from jira_telegram_bot.entities.user_config import UserConfig
from jira_telegram_bot.frameworks.scheduler.daily_task_tracker_job import (
    DailyTaskTrackerJob,
)
from jira_telegram_bot.settings.daily_task_tracker_settings import (
    DailyTaskTrackerSettings,
)
from jira_telegram_bot.use_cases.daily_task_tracking.send_evening_worklog_summary_use_case import (
    SendEveningWorklogSummaryUseCase,
)

DAY = date(2026, 11, 5)
EXCLUDE = DailyTaskTrackerSettings().EVENING_EXCLUDE_USERS
PREFIXES = DailyTaskTrackerSettings().EVENING_EXCLUDE_PREFIXES


def _worklog(key, hours, comment="", summary="عنوان"):
    return UserWorklog(issue_key=key, issue_summary=summary, hours=hours,
                       comment=comment)


def _user(jira, chat, telegram=None):
    return UserConfig(jira_username=jira, telegram_user_chat_id=chat,
                      telegram_username=telegram)


def _use_case(configs, worklogs=None):
    repo = Mock()
    repo.get_all_user_configs.return_value = configs
    tasks = Mock()
    tasks.get_user_worklogs_for_day = AsyncMock(return_value=worklogs or [])
    notifier = Mock()
    notifier._send_message = AsyncMock(return_value=True)
    return SendEveningWorklogSummaryUseCase(
        user_config_repository=repo,
        task_manager_repository=tasks,
        telegram_notifier=notifier,
        exclude_users=EXCLUDE,
        exclude_prefixes=PREFIXES,
        base_url="https://jira.example.com",
    ), tasks, notifier


class TestRecipients(unittest.TestCase):
    def test_only_real_people_with_a_chat_id_once(self):
        configs = {
            "alikaz3mi": _user("a_kazemi", 1, "alikaz3mi"),
            "GroupAnonymousBot": _user("a_kazemi", 1, "GroupAnonymousBot"),
            "nochat": _user("no_chat", None),
            "ghamari": _user("z_ghamari", 2, "ghamari"),
            "naeem": _user("naeem.mohammadi", 3, "naeem_mohammadi"),
            "emamdadi": _user("n_emamdadi", 4, "emamdadi"),
            "ParschatAI_support201": _user("parschatai_support201", 5),
            "heravi95": _user("A_heravi", 6, "heravi95"),
        }
        use_case, _, _ = _use_case(configs)

        self.assertEqual(
            sorted(use_case.recipients()), [("A_heravi", 6), ("a_kazemi", 1)],
        )

    def test_the_real_entry_wins_over_a_bot_alias_regardless_of_order(self):
        configs = {
            "GroupAnonymousBot": _user("a_kazemi", 1, "GroupAnonymousBot"),
            "alikaz3mi": _user("a_kazemi", 1, "alikaz3mi"),
        }
        use_case, _, _ = _use_case(configs)

        self.assertEqual(use_case.recipients(), [("a_kazemi", 1)])


class TestRender(unittest.TestCase):
    def setUp(self):
        self.use_case, _, _ = _use_case({})

    def test_splits_git_from_manual_and_reports_what_is_missing(self):
        text = self.use_case.render(
            [
                _worklog("PARSCHAT-1", 1.5, "[git] parschat: fix (abc1234)"),
                _worklog("PARSCHAT-1", 1.0, "جلسه"),
                _worklog("PARSCHAT-2", 0.5, "[git] x: y (def5678)"),
            ],
            DAY,
        )

        self.assertIn("<b>3</b> ساعت از 8", text)
        self.assertIn("ثبت‌شده از روی commitها: 2 ساعت", text)
        self.assertIn("ثبت دستی: 1 ساعت", text)
        self.assertIn("PARSCHAT-1</a> عنوان: 2.5 ساعت (git و دستی)", text)
        self.assertIn("PARSCHAT-2</a> عنوان: 0.5 ساعت (git)", text)
        self.assertIn("<b>5</b> ساعت از روز کاری ثبت نشده", text)

    def test_a_full_day_is_not_nagged(self):
        text = self.use_case.render([_worklog("A-1", 8.0, "x")], DAY)

        self.assertIn("کامل است", text)
        self.assertNotIn("ثبت نشده است", text)

    def test_an_empty_day_says_so_and_still_invites(self):
        text = self.use_case.render([], DAY)

        self.assertIn("هیچ ساعتی", text)
        self.assertIn("<b>8</b> ساعت از روز کاری", text)
        self.assertIn("ویس", text)

    def test_issue_titles_are_escaped(self):
        text = self.use_case.render([_worklog("A-1", 1, "x", "<b>&")], DAY)

        self.assertIn("&lt;b&gt;&amp;", text)


class TestExecute(unittest.TestCase):
    def test_sends_one_summary_per_recipient(self):
        use_case, tasks, notifier = _use_case(
            {"alikaz3mi": _user("a_kazemi", 1, "alikaz3mi")},
            [_worklog("A-1", 1, "[git] r: s (abc1234)")],
        )

        stats = asyncio.run(use_case.execute(DAY))

        tasks.get_user_worklogs_for_day.assert_awaited_once_with(
            "a_kazemi", DAY, "Asia/Tehran",
        )
        notifier._send_message.assert_awaited_once()
        self.assertEqual(notifier._send_message.await_args.args[0], 1)
        self.assertEqual(stats["summaries_sent"], 1)

    def test_a_jira_failure_sends_nothing_rather_than_an_empty_day(self):
        use_case, tasks, notifier = _use_case(
            {"alikaz3mi": _user("a_kazemi", 1, "alikaz3mi")},
        )
        tasks.get_user_worklogs_for_day.side_effect = RuntimeError("504")

        stats = asyncio.run(use_case.execute(DAY))

        notifier._send_message.assert_not_awaited()
        self.assertEqual(stats["errors"], 1)

    def test_one_failure_does_not_stop_the_others(self):
        use_case, tasks, notifier = _use_case({
            "a": _user("a_one", 1, "a"),
            "b": _user("b_two", 2, "b"),
        })
        tasks.get_user_worklogs_for_day.side_effect = [RuntimeError("x"), []]

        stats = asyncio.run(use_case.execute(DAY))

        self.assertEqual(stats["summaries_sent"], 1)
        self.assertEqual(stats["errors"], 1)


class TestWorklogEntity(unittest.TestCase):
    def test_git_marker(self):
        self.assertTrue(_worklog("A-1", 1, "[git] r: s (abc)").is_git)
        self.assertTrue(_worklog("A-1", 1, "  [git] r: s").is_git)
        self.assertFalse(_worklog("A-1", 1, "fixed the [git] hook").is_git)
        self.assertFalse(_worklog("A-1", 1, "").is_git)

    def test_parses_jiras_started_stamp(self):
        started = parse_worklog_started("2026-11-05T10:30:00.000+0330")

        self.assertEqual(started.utcoffset().total_seconds(), 3.5 * 3600)
        self.assertEqual(started.hour, 10)
        self.assertIsNone(parse_worklog_started("not a date"))
        self.assertIsNone(parse_worklog_started(None))


class TestWeekendSkip(unittest.TestCase):
    """Iran's weekend here is Friday, read in Tehran time."""

    def _job(self, now, exclude=True):
        settings = DailyTaskTrackerSettings(EXCLUDE_WEEKENDS=exclude)
        job = DailyTaskTrackerJob(Mock(), settings, Mock())
        import jira_telegram_bot.frameworks.scheduler.daily_task_tracker_job as mod

        class _Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz) if tz else now

        self._mod, self._orig = mod, mod.datetime
        mod.datetime = _Clock
        self.addCleanup(setattr, mod, "datetime", self._orig)
        return job

    def test_friday_is_skipped(self):
        # Fri 2026-11-06 08:00 Tehran
        job = self._job(datetime(2026, 11, 6, 4, 30, tzinfo=timezone.utc))
        self.assertTrue(job._should_skip_today())

    def test_saturday_and_thursday_are_working_days(self):
        for utc_day in (5, 7):  # Thu 11-05, Sat 11-07
            job = self._job(datetime(2026, 11, utc_day, 12, 30, tzinfo=timezone.utc))
            self.assertFalse(job._should_skip_today(), utc_day)

    def test_tehran_midnight_boundary(self):
        # Thu 20:30 UTC is already Fri 00:00 in Tehran
        job = self._job(datetime(2026, 11, 5, 20, 30, tzinfo=timezone.utc))
        self.assertTrue(job._should_skip_today())

    def test_can_be_switched_off(self):
        job = self._job(datetime(2026, 11, 6, 4, 30, tzinfo=timezone.utc), exclude=False)
        self.assertFalse(job._should_skip_today())

    def test_evening_summary_is_skipped_on_friday(self):
        job = self._job(datetime(2026, 11, 6, 12, 30, tzinfo=timezone.utc))
        job.send_evening_summary = Mock(execute=AsyncMock())

        asyncio.run(job._run_evening_summary())

        job.send_evening_summary.execute.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
