"""The support key results: working hours, verdicts, the report and its schedule."""

from __future__ import annotations

import json
import unittest
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

from jira_telegram_bot import DEFAULT_PATH
from jira_telegram_bot.adapters.ticketing.channel_file import load_support_okrs
from jira_telegram_bot.adapters.ticketing.channel_file import load_routing
from jira_telegram_bot.adapters.ticketing.jira_issue_tracker import JiraIssueTracker
from jira_telegram_bot.entities.status_change import StatusChange
from jira_telegram_bot.entities.ticketing import SupportKeyResult
from jira_telegram_bot.entities.ticketing import SupportOkrs
from jira_telegram_bot.entities.ticketing import TicketHistory
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.frameworks.ticketing.report_schedule import MAX_RETRIES
from jira_telegram_bot.frameworks.ticketing.report_schedule import RUN_ID
from jira_telegram_bot.frameworks.ticketing.report_schedule import ReportSchedule
from jira_telegram_bot.use_cases.ticketing.support_okr_report_use_case import SupportOkrReportUseCase
from jira_telegram_bot.utils.work_hours import work_hours
from tests.unit_tests.ticketing.fakes import FakeMessenger
from tests.unit_tests.ticketing.fakes import FakeTracker
from tests.unit_tests.ticketing.fakes import SUPPORT_CHANNEL

TEHRAN = ZoneInfo("Asia/Tehran")
REPORT_GROUP = -1009


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment in January 2027; the 2nd is a Saturday."""
    return datetime(2027, 1, day, hour, minute, tzinfo=TEHRAN)


def ticket(key: str, created: datetime, *moves, status: str = "") -> TicketHistory:
    """A ticket with (moment, from, to) moves, by a reviewer unless a fourth item names somebody."""
    changes = [
        StatusChange(
            issue_key=key,
            from_status=old,
            to_status=new,
            changed_at=when,
            actor=who[0] if who else "support205",
            project="PARSCHAT",
        )
        for when, old, new, *who in moves
    ]
    return TicketHistory(
        key=key,
        summary=f"summary <{key}>",
        status=status or (moves[-1][2] if moves else "Backlog"),
        created_at=created,
        moves=changes,
    )


class WorkHoursTest(unittest.TestCase):
    def test_nights_fridays_and_holidays_do_not_count(self):
        cases = [
            (at(2, 10), at(2, 12), 2),
            (at(2, 7), at(2, 20), 9),
            (at(2, 17), at(3, 10), 2),
            (at(7, 17), at(9, 10), 2),
            (at(8, 9), at(8, 18), 0),
            (at(2, 12), at(2, 10), 0),
        ]
        for start, end, expected in cases:
            with self.subTest(start=start, end=end):
                self.assertAlmostEqual(work_hours(start, end, TEHRAN), expected)
        self.assertEqual(work_hours(at(2, 9), at(3, 18), TEHRAN, holidays=[at(3, 0).date()]), 9)

    def test_moments_in_another_timezone(self):
        start = datetime(2027, 1, 2, 5, 30, tzinfo=timezone.utc)
        self.assertAlmostEqual(work_hours(start, start + timedelta(hours=1), TEHRAN), 1)


class ReportTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tracker = FakeTracker()
        self.okrs = load_support_okrs(DEFAULT_PATH / "config" / "support_okrs.yaml")
        self.results = {result.metric.value: result for result in self.okrs.key_results}
        self.routing = TicketRouting(
            team={"dev": []},
            channels=[{"name": "support", "chat_id": SUPPORT_CHANNEL, "project_key": "PARSCHAT"}],
        )
        self.report = SupportOkrReportUseCase(self.okrs, self.routing, self.tracker)

    def verdicts(self, history: TicketHistory, now: datetime) -> dict:
        return {name: self.report.verdict(result, history, now) for name, result in self.results.items()}

    def test_ticket_that_went_well(self):
        history = ticket(
            "PARSCHAT-1", at(2, 10), (at(2, 15), "Backlog", "Review"), (at(3, 10), "Review", "Done"),
        )  # fmt: skip
        self.assertEqual(
            self.verdicts(history, at(9, 9)),
            {"response": False, "fix": True, "confirm": True, "lasting": True},
        )

    def test_open_step_fails_only_when_its_time_is_over(self):
        history = ticket("PARSCHAT-1", at(2, 10))
        self.assertIsNone(self.verdicts(history, at(3, 18))["fix"])
        self.assertIs(self.verdicts(history, at(4, 12))["fix"], False)
        review = ticket("PARSCHAT-1", at(2, 10), (at(2, 12), "Backlog", "Review"))
        self.assertIsNone(self.verdicts(review, at(2, 17))["confirm"])
        self.assertIs(self.verdicts(review, at(4, 12))["confirm"], False)
        self.assertIsNone(self.verdicts(review, at(4, 12))["lasting"])

    def test_reopened_ticket_was_answered_but_did_not_last(self):
        history = ticket(
            "PARSCHAT-1",
            at(2, 10),
            (at(2, 12), "Backlog", "Review"),
            (at(2, 13), "Review", "To Do"),
            (at(9, 13), "To Do", "Review"),
            (at(9, 14), "Review", "Done"),
        )
        verdicts = self.verdicts(history, at(9, 15))
        self.assertIs(verdicts["confirm"], True)
        self.assertIs(verdicts["lasting"], False)

    def test_only_a_reviewer_confirms(self):
        def closed(hour, who, status="Done"):
            fix = (at(2, 11), "Backlog", "Review", "dev")
            return ticket("PARSCHAT-1", at(2, 10), fix, (at(3, hour), "Review", status, who))

        cases = [
            (closed(10, "support205"), True, True),
            (closed(10, "DEV"), None, None),
            (closed(10, None), None, None),
            (closed(17, "dev"), False, None),
            (closed(10, "support205", "To Do"), True, False),
        ]
        for history, confirm, lasting in cases:
            with self.subTest(move=history.moves[-1]):
                verdicts = self.verdicts(history, at(9, 9))
                self.assertIs(verdicts["confirm"], confirm)
                self.assertIs(verdicts["lasting"], lasting)

    async def test_each_side_has_its_own_part(self):
        fix = (at(2, 11), "Backlog", "Review", "dev")
        self.tracker.past = [
            ticket("PARSCHAT-1", at(2, 10)),
            ticket("PARSCHAT-2", at(2, 10), fix),
            ticket("PARSCHAT-3", at(2, 10), fix, (at(2, 12), "Review", "Done", "dev")),
        ]
        technical, reviewers = (await self.report.execute(at(9, 9))).split("فروش و پشتیبانی (تاییدکننده)")
        self.assertIn("PARSCHAT-1", technical)
        self.assertNotIn("PARSCHAT-2", technical)
        self.assertIn("PARSCHAT-2", reviewers)
        self.assertIn("بدون تایید فروش یا پشتیبانی: 1 تیکت", reviewers)
        self.assertNotIn("PARSCHAT-1<", reviewers)

    async def test_first_answer_is_the_time_the_assignee_gives(self):
        def given(key, *moments):
            return ticket(key, at(2, 10)).model_copy(update={"fix_time_given_at": next(iter(moments), None)})

        waiting = given("PARSCHAT-3")
        self.assertIsNone(self.verdicts(waiting, at(2, 11, 45))["response"])
        self.assertIs(self.verdicts(waiting, at(2, 12, 5))["response"], False)
        fixed_at_once = ticket("PARSCHAT-4", at(2, 10), (at(2, 11), "Backlog", "Review"))
        self.assertIs(self.verdicts(fixed_at_once, at(2, 15))["response"], True)
        self.tracker.past = [given("PARSCHAT-1", at(2, 11, 50)), given("PARSCHAT-2", at(2, 12, 10)), waiting]
        self.assertIn("از اول فصل: 33٪ از 3 تیکت", await self.report.execute(at(2, 15)))

    async def test_report_leaves_out_what_does_not_count(self):
        done = (at(3, 11), "Backlog", "Review"), (at(3, 12), "Review", "Done")
        self.tracker.past = [
            ticket("PARSCHAT-1", at(3, 10), *done),
            ticket("PARSCHAT-2", at(3, 10), status="Cancel"),
            ticket("PARSCHAT-3", datetime(2026, 12, 21, 12, tzinfo=TEHRAN)),
            ticket("PARSCHAT-4", at(4, 9)),
        ]
        text = await self.report.execute(at(9, 9))
        self.assertIn("🔴 <b>اعلام رفع مشکل", text)
        self.assertIn("از اول فصل: 50٪ از 2 تیکت", text)
        self.assertIn("🟢 <b>رفع مشکل بدون باز شدن دوباره", text)
        self.assertIn("منتظر رفع: 1 تیکت", text)
        self.assertIn('<a href="https://jira/browse/PARSCHAT-4">PARSCHAT-4</a> summary &lt;PARSCHAT-4&gt;', text)
        self.assertIn("هنوز تایید نشده", text)
        self.assertNotIn("PARSCHAT-2", text)

    async def test_no_tickets_is_no_data_not_success(self):
        text = await self.report.execute(at(9, 9))
        self.assertEqual(text.count("⚪️"), 4)
        self.assertNotIn("100", text)
        self.assertLess(len(text), 4096)

    async def test_week_is_told_apart_from_the_period(self):
        self.tracker.past = [
            ticket("PARSCHAT-1", at(2, 10), (at(9, 10), "Backlog", "Done")),
            ticket("PARSCHAT-2", at(16, 10), (at(16, 11), "Backlog", "Done")),
        ]
        text = await self.report.execute(at(18, 9))
        self.assertIn("از اول فصل: 50٪ از 2 تیکت\nتیکت‌های هفته گذشته: 100٪ از 1 تیکت", text)


class ReportScheduleTest(unittest.IsolatedAsyncioTestCase):
    def build(self, chat_id=REPORT_GROUP) -> ReportSchedule:
        okrs = load_support_okrs(DEFAULT_PATH / "config" / "support_okrs.yaml")
        self.scheduler = AsyncMock()
        self.tickets = MagicMock()
        self.tickets.last_run.return_value = None
        self.messenger = FakeMessenger()
        self.report = AsyncMock()
        self.report.execute.return_value = "گزارش"
        return ReportSchedule(
            self.scheduler,
            okrs.model_copy(update={"report_chat_id": chat_id}),
            TicketRouting(channels=[]),
            self.tickets,
            self.messenger,
            self.report,
        )

    async def test_off_without_a_group(self):
        await self.build(chat_id=None).start()
        self.scheduler.schedule_cron_job.assert_not_awaited()

    async def test_runs_every_saturday(self):
        await self.build().start()
        self.assertEqual(self.scheduler.schedule_cron_job.await_args.args[1], "0 9 * * sat")
        self.scheduler.schedule_once.assert_not_awaited()

    async def test_missed_report_is_sent_after_the_start(self):
        schedule = self.build()
        self.tickets.last_run.return_value = at(2, 9, 1)
        self.assertTrue(schedule._missed(at(9, 12)))
        self.assertFalse(schedule._missed(at(8, 12)))
        self.assertFalse(schedule._missed(at(13, 12)))

    async def test_sent_once(self):
        await self.build().run()
        self.assertEqual([message["chat"] for message in self.messenger.sent], [REPORT_GROUP])
        self.assertEqual(self.tickets.set_last_run.call_args.args[0], RUN_ID)
        self.scheduler.schedule_once.assert_not_awaited()

    async def test_repeated_until_it_works(self):
        schedule = self.build()
        self.report.execute.side_effect = RuntimeError("Jira is down")
        await schedule.run()
        self.tickets.set_last_run.assert_not_called()
        self.scheduler.schedule_once.assert_awaited_once()
        await schedule.run(MAX_RETRIES)
        self.scheduler.schedule_once.assert_awaited_once()


class HistoryTest(unittest.IsolatedAsyncioTestCase):
    async def test_reads_the_changelog(self):
        def entry(created, *items):
            return SimpleNamespace(created=created, items=list(items), author=SimpleNamespace(name="dev"))

        def item(field, old, new):
            return SimpleNamespace(field=field, fromString=old, toString=new, **{"from": old, "to": new})

        note = SimpleNamespace(
            created="2027-01-02T12:00:02.000+0330",
            author=SimpleNamespace(name="dev"),
            body="h6. Ticket bot: fix reported by [~real]",
        )

        def issue(key, created):
            fields = SimpleNamespace(
                summary="s",
                status=SimpleNamespace(name="Done"),
                created=created,
                assignee=SimpleNamespace(key="b"),
                comment=SimpleNamespace(comments=[note]),
            )
            histories = [
                entry("2027-01-03T10:00:00.000+0330", item("status", "Review", "Done")),
                entry("2027-01-02T12:00:00.000+0330", item("assignee", "a", "b"), item("status", "To Do", "Review")),
                entry("2027-01-02T11:00:00.000+0330", item("duedate", None, "2027-01-03")),
            ]
            return SimpleNamespace(key=key, fields=fields, changelog=SimpleNamespace(histories=histories))

        client = MagicMock()
        client.current_user.return_value = "dev"
        client.search_issues.return_value = [
            issue("PARSCHAT-1", "2027-01-01T23:59:00.000+0330"),
            issue("PARSCHAT-2", "2027-01-02T10:00:00.000+0330"),
        ]
        found = await JiraIssueTracker(client, "https://jira").histories(["PARSCHAT"], "telegram-issue", at(2, 0))
        self.assertEqual([history.key for history in found], ["PARSCHAT-2"])
        self.assertEqual([move.to_status for move in found[0].moves], ["Review", "Done"])
        self.assertEqual([move.actor for move in found[0].moves], ["real", None])
        self.assertEqual(found[0].fix_time_given_at, at(2, 11))
        self.assertEqual(client.search_issues.call_args.kwargs["expand"], "changelog")
        self.assertIn('created >= "2027-01-01"', client.search_issues.call_args.args[0])


class ConfigTest(unittest.TestCase):
    def test_speed_needs_a_limit(self):
        with self.assertRaises(ValueError):
            SupportKeyResult(metric="fix", title="t", target_percent=80, owner="o")

    def test_dashboard_has_the_same_targets(self):
        okrs: SupportOkrs = load_support_okrs(DEFAULT_PATH / "config" / "support_okrs.yaml")
        board = json.loads((DEFAULT_PATH / "docs" / "grafana" / "support-okrs.json").read_text(encoding="utf-8"))
        panels = {panel["id"]: panel for panel in board["panels"]}
        constants = {item["name"]: item["query"] for item in board["templating"]["list"] if item["type"] == "constant"}
        routing = load_routing(DEFAULT_PATH / "config" / "ticketing_channels.yaml")
        self.assertEqual(constants["tech_team"].split(","), list(routing.team))
        self.assertEqual(constants["holidays"], ",".join(day.isoformat() for day in okrs.workday.holidays))
        tiles = {"response": 18, "fix": 11, "confirm": 12, "lasting": 13}
        for result in okrs.key_results:
            with self.subTest(result=result.metric.value):
                self.assertEqual(float(constants[f"{result.metric.value}_target"]), result.target_percent)
                green = panels[tiles[result.metric.value]]["fieldConfig"]["defaults"]["thresholds"]["steps"][-1]
                self.assertEqual((green["color"], green["value"]), ("green", result.target_percent))
                if result.within_hours:
                    self.assertEqual(float(constants[f"{result.metric.value}_hours"]), result.within_hours)


if __name__ == "__main__":
    unittest.main()
