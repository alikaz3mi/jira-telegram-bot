"""Whole flows: Telegram updates in, Jira state and messages out."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path
from unittest.mock import AsyncMock
from unittest.mock import patch

from lagom import Container
from lagom import Singleton
from telegram import Bot
from telegram import Update
from telegram import User
from telegram import WebhookInfo
from telegram.error import TimedOut
from telegram.ext import Application

from jira_telegram_bot.adapters.ticketing.sqlite_ticket_repository import SqliteTicketRepository
from jira_telegram_bot.adapters.ticketing.user_config_directory import UserConfigDirectory
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.frameworks.ticketing import ticketing_bot
from jira_telegram_bot.frameworks.ticketing.container import build_container
from jira_telegram_bot.frameworks.ticketing.ticketing_bot import TicketingBot
from jira_telegram_bot.settings.ticketing_settings import TicketingSettings
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.handle_command_use_case import ALIASES
from jira_telegram_bot.use_cases.ticketing.review_open_tickets_use_case import ReviewOpenTicketsUseCase
from tests.unit_tests.ticketing.fakes import DEVELOPER
from tests.unit_tests.ticketing.fakes import FakeDecisions
from tests.unit_tests.ticketing.fakes import FakeMessenger
from tests.unit_tests.ticketing.fakes import FakeTracker
from tests.unit_tests.ticketing.fakes import FakeUsers
from tests.unit_tests.ticketing.fakes import MANAGER
from tests.unit_tests.ticketing.fakes import POSTER
from tests.unit_tests.ticketing.fakes import SOCIAL_CHANNEL
from tests.unit_tests.ticketing.fakes import SOCIAL_GROUP
from tests.unit_tests.ticketing.fakes import STRANGER
from tests.unit_tests.ticketing.fakes import SUPPORT_CHANNEL
from tests.unit_tests.ticketing.fakes import SUPPORT_GROUP

GROUP_OF = {SUPPORT_CHANNEL: SUPPORT_GROUP, SOCIAL_CHANNEL: SOCIAL_GROUP}
HANDLES = {POSTER: "Support205", DEVELOPER: "Devel", MANAGER: "Boss", STRANGER: "Dev_old"}
BUG_TEXT = "#BUG #ID4719\nویجت پشتیبانی پنل فعال نیست\nsoorsatan@example.com\nq46mAawDs576ZsX"


def routing() -> TicketRouting:
    return TicketRouting(
        team={"dev": ["رضا موسوی", "موسوی"], "boss": ["نادر رییس‌زاده"]},
        channels=[
            {
                "name": "support",
                "chat_id": SUPPORT_CHANNEL,
                "project_key": "PARSCHAT",
                "label": "support.parschat",
                "managers": ["boss"],
            },
            {
                "name": "social",
                "chat_id": SOCIAL_CHANNEL,
                "project_key": "PARSCHAT",
                "label": "social.parschat",
                "default_assignee": "dev",
            },
        ],
    )


class TicketingFlowTest(unittest.IsolatedAsyncioTestCase):
    """Drives the real wiring; only the outside world is faked."""

    async def asyncSetUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "tickets.sqlite3"
        self.tracker, self.messenger, self.decisions = FakeTracker(), FakeMessenger(), FakeDecisions()
        self.clock = datetime.now(timezone.utc) - timedelta(hours=10)
        self.next_id = 500
        self.build()

    def build(self) -> None:
        self.container = Container(build_container())
        self.container[TicketingSettings] = Singleton(lambda: TicketingSettings(_env_file=None))
        self.container[TicketRouting] = Singleton(routing)
        self.container[Application] = Singleton(lambda: Application.builder().token("2:b").build())
        self.container[TicketRepositoryInterface] = Singleton(lambda: SqliteTicketRepository(self.path))
        self.container[PeopleDirectoryInterface] = Singleton(lambda: UserConfigDirectory(FakeUsers()))
        self.container[IssueTrackerInterface] = Singleton(lambda: self.tracker)
        self.container[MessengerInterface] = Singleton(lambda: self.messenger)
        self.container[DecisionModelInterface] = Singleton(lambda: self.decisions)
        self.bot = self.container[TicketingBot]
        self.bot._menu_published = True
        self.tickets = self.container[TicketRepositoryInterface]
        self.addCleanup(self.tickets.close)
        application = self.bot.application
        application._initialized = True
        application.bot._bot_user = User(id=2, first_name="ticket", is_bot=True, username="ticket_bot")

    async def feed(self, **update: dict) -> None:
        """Hand one raw update to the application, as polling would."""
        application = self.bot.application
        await application.process_update(Update.de_json({"update_id": 1, **update}, application.bot))

    def tick(self) -> int:
        self.clock += timedelta(minutes=5)
        return int(self.clock.timestamp())

    async def post(self, text: str, channel: int = SUPPORT_CHANNEL, message_id: int = 100, **extra: object) -> None:
        body = {"text": text} if "photo" not in extra else {"caption": text}
        await self.feed(
            channel_post={
                "message_id": message_id,
                "date": self.tick(),
                "chat": {"id": channel, "type": "channel", "title": "c"},
                "from": {"id": POSTER, "is_bot": False, "first_name": "S", "username": HANDLES[POSTER]},
                **body,
                **extra,
            },
        )

    async def forward(
        self,
        channel: int = SUPPORT_CHANNEL,
        message_id: int = 100,
        group_message: int = 7,
        origin: dict | None = None,
    ) -> None:
        chat = {"id": channel, "type": "channel", "title": "c"}
        await self.feed(
            message={
                "message_id": group_message,
                "date": self.tick(),
                "chat": {"id": GROUP_OF[channel], "type": "supergroup", "title": "g"},
                "from": {"id": 777000, "is_bot": False, "first_name": "Telegram"},
                "sender_chat": chat,
                "is_automatic_forward": True,
                "forward_origin": origin or {"type": "channel", "date": 1, "chat": chat, "message_id": message_id},
                "text": "copy",
            },
        )

    async def write(self, user: int, text: str, channel: int = SUPPORT_CHANNEL, thread: int = 7, **extra: object) -> int:
        self.next_id += 1
        await self.feed(
            message={
                "message_id": self.next_id,
                "date": self.tick(),
                "chat": {"id": GROUP_OF[channel], "type": "supergroup", "title": "g"},
                "from": {"id": user, "is_bot": False, "first_name": "U", "username": HANDLES[user]},
                "message_thread_id": thread,
                "text": text,
                **extra,
            },
        )
        return self.next_id

    async def tap(self, user: int, data: str) -> None:
        with patch.object(Bot, "answer_callback_query", new=AsyncMock()):
            await self.feed(
                callback_query={
                    "id": "1",
                    "chat_instance": "1",
                    "from": {"id": user, "is_bot": False, "first_name": "U", "username": HANDLES[user]},
                    "data": data,
                },
            )

    async def run_schedule(self) -> None:
        channel = self.container[TicketRouting].find(SUPPORT_CHANNEL)
        await self.container[ReviewOpenTicketsUseCase].execute(channel)

    async def open_bug(self) -> None:
        await self.post(BUG_TEXT)
        await self.forward()
        await self.write(DEVELOPER, "/assign")
        self.messenger.sent.clear()

    @property
    def issue(self):
        return self.tracker.issues["PARSCHAT-1"]

    @property
    def last(self) -> dict:
        return self.messenger.sent[-1]


class CreationTest(TicketingFlowTest):
    async def test_post_becomes_labelled_issue_in_parschat(self) -> None:
        await self.post(BUG_TEXT)
        draft = self.tracker.drafts[0]
        self.assertEqual(draft.project_key, "PARSCHAT")
        self.assertEqual(draft.issue_type, "Bug")
        self.assertEqual(draft.summary, "ویجت پشتیبانی پنل فعال نیست")
        self.assertEqual(draft.labels, ["telegram-issue", "support.parschat", "#BUG", "#ID4719"])
        self.assertEqual(draft.reporter, "support205")
        self.assertIn(BUG_TEXT.replace("q46mAawDs576ZsX", "[hidden]"), draft.description)

    async def test_same_message_id_in_two_channels_stays_apart(self) -> None:
        await self.post("خطای اول در پنل")
        await self.post("خطای دوم در سوشال", channel=SOCIAL_CHANNEL)
        await self.forward()
        await self.forward(channel=SOCIAL_CHANNEL)
        await self.write(POSTER, "برای سوشال", channel=SOCIAL_CHANNEL)
        self.assertIn("social.parschat", self.tracker.drafts[1].labels)
        self.assertEqual(self.tracker.issues["PARSCHAT-1"].comments, [])
        self.assertEqual(len(self.tracker.issues["PARSCHAT-2"].comments), 1)
        self.assertEqual([m["chat"] for m in self.messenger.sent], [SUPPORT_GROUP, SOCIAL_GROUP])

    async def test_announced_once_whichever_side_is_first(self) -> None:
        await self.forward()
        await self.post(BUG_TEXT)
        await self.forward()
        self.assertEqual(len(self.messenger.sent), 1)
        self.assertEqual(self.last["reply_to"], 7)
        self.assertIn("PARSCHAT-1", self.last["text"])

    async def test_redelivered_post_creates_nothing(self) -> None:
        await self.post(BUG_TEXT)
        await self.post(BUG_TEXT)
        self.assertEqual(len(self.tracker.drafts), 1)

    async def test_unknown_channel_and_commands_are_ignored(self) -> None:
        await self.post("متن", channel=-1009)
        await self.post("/start")
        self.assertEqual(self.tracker.drafts, [])

    async def test_album_is_one_issue_with_every_file(self) -> None:
        photo = lambda name: [{"file_id": name, "file_unique_id": name, "width": 1, "height": 1, "file_size": 5}]
        with patch.object(ticketing_bot, "ALBUM_WAIT_SECONDS", 0.01):
            await self.post("", message_id=100, media_group_id="g", photo=photo("a"))
            await self.post("خطا در صفحه ورود", message_id=101, media_group_id="g", photo=photo("b"))
            await asyncio.sleep(0.1)
        self.assertEqual(len(self.tracker.drafts), 1)
        self.assertEqual(self.tracker.drafts[0].summary, "خطا در صفحه ورود")
        self.assertEqual([f[1] for f in self.tracker.files], ["photo_100.jpg", "photo_101.jpg"])
        await self.forward(message_id=101, group_message=8)
        await self.write(POSTER, "توضیح", thread=8)
        self.assertEqual(len(self.issue.comments), 1)

    async def test_model_outage_still_creates_a_ticket(self) -> None:
        self.decisions.down = True
        await self.post("سلام دوستان\nصفحه ورود باز نمی‌شود")
        self.assertEqual(self.tracker.drafts[0].issue_type, "Task")

    async def test_jira_outage_is_retried_after_a_restart(self) -> None:
        self.tracker.down = True
        await self.post(BUG_TEXT)
        for _ in range(20):
            await self.bot.sync_job()
        self.tracker.down = False
        self.build()
        await self.bot.sync_job()
        await self.bot.sync_job()
        self.assertEqual(len(self.tracker.drafts), 1)
        self.assertEqual(self.tickets.by_issue("PARSCHAT-1").stage, TicketStage.OPEN)

    async def test_refused_issue_is_given_up_and_reported(self) -> None:
        self.tracker.rejecting = True
        await self.forward()
        await self.post(BUG_TEXT)
        for _ in range(10):
            await self.bot.sync_job()
        self.assertEqual(len(self.messenger.sent), 1)
        self.assertIn("دستی", self.last["text"])

    async def test_post_forwarded_from_a_person_keeps_its_thread(self) -> None:
        origin = {"type": "hidden_user", "date": 5, "sender_user_name": "مشتری"}
        for number, copy_first in ((100, False), (200, True)):
            origin["date"] = number
            if copy_first:
                await self.forward(message_id=number, group_message=number, origin=origin)
            await self.post(f"خطای شماره {number} پنل", message_id=number, forward_origin=origin)
            if not copy_first:
                await self.forward(message_id=number, group_message=number, origin=origin)
            await self.write(POSTER, "توضیح", thread=number)
        self.assertEqual([len(issue.comments) for issue in self.tracker.issues.values()], [1, 1])
        self.assertEqual([message["reply_to"] for message in self.messenger.sent], [100, 200])

    async def test_post_forwarded_from_the_other_channel_is_its_own_ticket(self) -> None:
        await self.post(BUG_TEXT)
        await self.forward()
        support = {"type": "channel", "title": "c", "id": SUPPORT_CHANNEL}
        origin = {"type": "channel", "date": 1, "chat": support, "message_id": 100}
        await self.post(BUG_TEXT, channel=SOCIAL_CHANNEL, message_id=40, forward_origin=origin)
        await self.forward(channel=SOCIAL_CHANNEL, message_id=40, group_message=9, origin=origin)
        await self.write(POSTER, "برای سوشال", channel=SOCIAL_CHANNEL, thread=9)
        self.assertEqual(self.issue.comments, [])
        self.assertEqual(len(self.tracker.issues["PARSCHAT-2"].comments), 1)

    async def test_retry_adopts_an_issue_whose_answer_was_lost(self) -> None:
        original = self.tracker.create

        async def created_but_timed_out(draft):
            await original(draft)
            raise ConnectionError("504")

        self.tracker.create = created_but_timed_out
        await self.post(BUG_TEXT)
        self.tracker.create = original
        await self.bot.sync_job()
        self.assertEqual(len(self.tracker.drafts), 1)
        self.assertIsNotNone(self.tickets.by_issue("PARSCHAT-1"))

    async def test_private_data_never_reaches_the_model(self) -> None:
        await self.post("پنل باز نمی‌شود\nkardel.web@gmail.com\nq46mAawDs576ZsX\nرمز: abcd\n09121234567")
        seen = str(self.decisions.states)
        for secret in ("kardel", "q46mAawDs576ZsX", "abcd", "9121234567"):
            self.assertNotIn(secret, seen)


    async def test_password_in_a_comment_is_not_saved_in_jira(self) -> None:
        await self.post(BUG_TEXT)
        await self.forward()
        await self.write(POSTER, "ورود: a.b12@example.com\nabcdefgh")
        self.assertIn("a.b12@example.com\n[hidden]", self.issue.comments[0].body)


class ResolveTest(TicketingFlowTest):
    async def test_two_steps_with_reason(self) -> None:
        await self.open_bug()
        await self.write(DEVELOPER, "/fixed")
        self.assertEqual(self.issue.status, "Backlog")
        self.assertEqual([b[0] for b in self.last["buttons"]], ["Implementation Error", "Environment / Config"])
        await self.tap(DEVELOPER, self.last["buttons"][1][1])
        self.assertEqual((self.issue.status, self.issue.root_cause), ("Review", "Environment / Config"))
        self.assertIn("@Support205", self.last["text"])
        await self.write(POSTER, "/resolve")
        self.assertEqual(self.issue.status, "Done")

    async def test_only_the_responsible_person_may_act(self) -> None:
        await self.open_bug()
        await self.write(POSTER, "/fixed")
        self.assertEqual(self.messenger.sent[-1]["buttons"], [])
        await self.write(DEVELOPER, "/fixed")
        data = self.last["buttons"][0][1]
        await self.tap(POSTER, data)
        self.assertIsNone(self.issue.root_cause)
        await self.tap(DEVELOPER, data)
        await self.write(DEVELOPER, "/resolve")
        self.assertEqual(self.issue.status, "Review")
        await self.write(MANAGER, "/done")
        self.assertEqual(self.issue.status, "Done")

    async def test_taken_over_handle_and_anonymous_admin_are_refused(self) -> None:
        await self.open_bug()
        with patch.dict(HANDLES, {STRANGER: "Devel"}):
            await self.write(STRANGER, "/fixed")
        await self.write(DEVELOPER, "/fixed", sender_chat={"id": SUPPORT_GROUP, "type": "supergroup", "title": "g"})
        self.assertTrue(all(not message["buttons"] for message in self.messenger.sent))

    async def test_task_without_reason_field_goes_straight_to_review(self) -> None:
        self.decisions.choices["issue_type"] = "Task"
        await self.post("برآورد قیمت راه اندازی")
        await self.forward()
        await self.write(DEVELOPER, "/assign")
        await self.write(DEVELOPER, "/fixed@ticket_bot")
        self.assertEqual(self.issue.status, "Review")

    async def test_reopen(self) -> None:
        await self.test_two_steps_with_reason()
        await self.write(POSTER, "/reopen")
        self.assertEqual(self.issue.status, "Backlog")
        self.assertEqual(self.tickets.by_issue("PARSCHAT-1").stage, TicketStage.OPEN)

    async def test_refused_transition_is_not_reported_as_success(self) -> None:
        await self.test_task_without_reason_field_goes_straight_to_review()
        self.tracker.down = True
        await self.write(POSTER, "/resolve")
        self.assertIn("نپذیرفت", self.last["text"])
        self.assertEqual(self.tickets.by_issue("PARSCHAT-1").stage, TicketStage.REVIEW)

    async def test_command_for_another_bot_is_left_alone(self) -> None:
        await self.open_bug()
        await self.write(DEVELOPER, "/fixed@other_bot")
        self.assertEqual(self.messenger.sent, [])
        self.assertEqual(self.issue.comments, [])


class ScheduleTest(TicketingFlowTest):
    async def test_model_reads_both_steps_from_the_conversation(self) -> None:
        await self.open_bug()
        await self.write(DEVELOPER, "حل شد")
        await self.write(POSTER, "ممنون، الان درست کار می‌کند")
        self.decisions.probability = 0.95
        await self.run_schedule()
        self.assertEqual(self.issue.status, "Backlog")
        buttons = next(m["buttons"] for m in self.messenger.sent if m["buttons"])
        await self.tap(DEVELOPER, buttons[0][1])
        self.assertEqual(self.issue.status, "Review")
        await self.run_schedule()
        self.assertEqual(self.issue.status, "Done")
        self.assertEqual(self.decisions.states[-1]["messages"], ["ممنون، الان درست کار می‌کند"])

    async def test_only_the_assignees_words_count_as_a_fix(self) -> None:
        await self.open_bug()
        await self.write(POSTER, "حل شد")
        self.decisions.probability = 0.99
        await self.run_schedule()
        self.assertEqual(self.decisions.states, [])
        self.assertEqual(self.issue.status, "Backlog")

    async def test_unsure_answer_changes_nothing_and_is_not_asked_twice(self) -> None:
        await self.open_bug()
        await self.write(DEVELOPER, "دارم بررسی می‌کنم")
        self.decisions.probability = 0.84
        await self.run_schedule()
        await self.run_schedule()
        self.assertEqual(len(self.decisions.states), 1)
        self.assertEqual(self.tickets.by_issue("PARSCHAT-1").stage, TicketStage.OPEN)
        self.assertFalse(any(message["buttons"] for message in self.messenger.sent))

    async def test_old_confirmation_does_not_close_a_reopened_ticket(self) -> None:
        await self.test_model_reads_both_steps_from_the_conversation()
        await self.write(POSTER, "/reopen")
        asked = len(self.decisions.states)
        await self.run_schedule()
        self.assertEqual(len(self.decisions.states), asked)
        self.assertEqual(self.issue.status, "Backlog")

    async def test_reminder_names_who_has_to_act(self) -> None:
        await self.open_bug()
        await self.run_schedule()
        self.assertEqual(self.last["chat"], SUPPORT_GROUP)
        self.assertIn("@Devel", self.last["text"])
        self.assertIn("https://t.me/c/", self.last["text"])

    async def test_unassigned_ticket_is_brought_to_the_manager(self) -> None:
        await self.post(BUG_TEXT)
        await self.forward()
        await self.run_schedule()
        self.assertIn("@Boss", self.last["text"])

    async def test_no_reminder_for_a_closed_or_fresh_ticket(self) -> None:
        await self.open_bug()
        self.tracker.change("PARSCHAT-1", status="Done", done=True)
        await self.run_schedule()
        self.clock = datetime.now(timezone.utc)
        await self.post("مشکل تازه در پنل", message_id=200)
        await self.forward(message_id=200, group_message=20)
        self.messenger.sent.clear()
        await self.run_schedule()
        self.assertEqual(self.messenger.sent, [])


class AutoAssignTest(TicketingFlowTest):
    async def open_unassigned(self, text: str = BUG_TEXT) -> None:
        await self.post(text)
        await self.forward()
        self.messenger.sent.clear()

    async def test_first_team_member_to_answer_gets_the_ticket(self) -> None:
        await self.open_unassigned()
        await self.write(POSTER, "کسی بررسی می‌کنه؟")
        self.assertIsNone(self.issue.assignee)
        await self.write(DEVELOPER, "دارم نگاه می‌کنم")
        await self.write(MANAGER, "من هم دیدم")
        self.assertEqual(self.issue.assignee, "dev")
        self.assertEqual(self.tickets.by_issue("PARSCHAT-1").assignee, "dev")

    async def test_mentioned_person_goes_before_the_writer(self) -> None:
        await self.open_unassigned()
        await self.write(MANAGER, "@Devel لطفا ببین")
        self.assertEqual(self.issue.assignee, "dev")
        self.assertEqual(self.decisions.states, [])

    async def test_mention_in_the_post_itself(self) -> None:
        await self.post("ویجت پنل فعال نیست\n@Devel")
        self.assertEqual(self.issue.assignee, "dev")

    async def test_persian_name_needs_the_model_to_agree(self) -> None:
        await self.open_unassigned()
        self.decisions.probability = 0.2
        await self.write(POSTER, "مشتری ما آقای موسوی، دوباره پیام داد")
        self.assertIsNone(self.issue.assignee)
        self.decisions.probability = 0.95
        await self.write(POSTER, "آقای موسوي، لطفا بررسی کنید")
        self.assertEqual(self.issue.assignee, "dev")

    async def test_owned_ticket_moves_only_when_handed_over(self) -> None:
        await self.open_unassigned()
        await self.write(DEVELOPER, "دیدم")
        self.decisions.probability = 0.3
        await self.write(DEVELOPER, "با @Boss صحبت کردم")
        self.assertEqual(self.issue.assignee, "dev")
        self.decisions.probability = 0.95
        await self.write(DEVELOPER, "@Boss این با شماست")
        self.assertEqual(self.issue.assignee, "boss")

    async def test_nobody_else_is_ever_assigned(self) -> None:
        await self.open_unassigned()
        self.decisions.probability = 1
        await self.write(STRANGER, "@Devel ببین")
        await self.write(POSTER, "@Support205 خودم")
        await self.write(POSTER, "@Devel @Boss یکی ببیند")
        await self.write(DEVELOPER, "دیدم", sender_chat={"id": SUPPORT_GROUP, "type": "supergroup", "title": "g"})
        self.assertIsNone(self.issue.assignee)

    async def test_schedule_finds_an_owner_among_earlier_answers(self) -> None:
        await self.open_unassigned()
        self.tracker.down = True
        await self.write(DEVELOPER, "رمز کاربر اشتباه است")
        self.tracker.down = False
        self.assertIsNone(self.issue.assignee)
        await self.run_schedule()
        self.assertEqual(self.issue.assignee, "dev")


class JobsTest(TicketingFlowTest):
    async def test_start_schedules_the_sync_and_every_enabled_channel(self) -> None:
        info = AsyncMock(return_value=WebhookInfo(url="", has_custom_certificate=False, pending_update_count=0))
        menu, removed = AsyncMock(side_effect=[TimedOut(), None]), AsyncMock()
        self.bot._menu_published = False
        with (
            patch.object(Bot, "get_webhook_info", new=info),
            patch.object(Bot, "set_my_commands", new=menu),
            patch.object(Bot, "delete_my_commands", new=removed),
        ):
            await self.bot.start_jobs(self.bot.application)
            await self.bot.sync_job()
            await self.bot.sync_job()
        self.assertEqual(menu.await_count, 2)
        self.assertTrue({name for name, _ in menu.call_args.kwargs["commands"]} <= set(ALIASES))
        self.assertEqual(menu.call_args.kwargs["scope"].type, "all_group_chats")
        jobs = {job.id: job.next_run_time for job in self.bot._scheduler._scheduler.get_jobs()}
        await self.bot.stop_jobs(self.bot.application)
        self.assertEqual(set(jobs), {"ticketing-sync", "ticketing-review-support", "ticketing-review-social"})
        run = jobs["ticketing-review-support"]
        self.assertIn(run.hour, (10, 16))
        self.assertIn(run.strftime("%a"), ("Sat", "Sun", "Mon", "Tue", "Wed"))


class SyncTest(TicketingFlowTest):
    async def test_changes_in_jira_reach_the_thread_once(self) -> None:
        await self.open_bug()
        self.tracker.comment("PARSCHAT-1", "boss", "لطفا <سریع> [~dev]")
        self.tracker.change("PARSCHAT-1", status="In Progress", due_date="2027-01-05")
        await self.bot.sync_job()
        await self.bot.sync_job()
        texts = [message["text"] for message in self.messenger.sent]
        self.assertEqual(len(texts), 3)
        self.assertTrue(any("&lt;سریع&gt; @Devel" in text for text in texts))
        self.assertEqual([d[0] for d in self.messenger.direct][-1], DEVELOPER)

    async def test_the_bots_own_work_is_not_announced_again(self) -> None:
        await self.open_bug()
        await self.write(POSTER, "یک توضیح")
        await self.write(DEVELOPER, "/fixed")
        await self.tap(DEVELOPER, self.last["buttons"][0][1])
        self.messenger.sent.clear()
        await self.bot.sync_job()
        self.assertEqual(self.messenger.sent, [])

    async def test_review_set_in_jira_still_needs_a_reason(self) -> None:
        await self.open_bug()
        self.tracker.change("PARSCHAT-1", status="Review")
        await self.bot.sync_job()
        self.assertTrue(self.last["buttons"])
        await self.write(POSTER, "/resolve")
        self.assertEqual(self.issue.status, "Review")

    async def test_confirmation_given_before_the_reason_still_counts(self) -> None:
        await self.open_bug()
        self.tracker.change("PARSCHAT-1", status="Review")
        await self.bot.sync_job()
        buttons = self.last["buttons"]
        self.clock = datetime.now(timezone.utc)
        await self.write(POSTER, "درست شد، ممنون")
        self.decisions.probability = 0.95
        await self.run_schedule()
        self.assertEqual(self.issue.status, "Review")
        await self.tap(DEVELOPER, buttons[0][1])
        await self.run_schedule()
        self.assertEqual(self.issue.status, "Done")

    async def test_edited_message_updates_its_comment(self) -> None:
        await self.open_bug()
        number = await self.write(POSTER, "قبل")
        await self.feed(
            edited_message={
                "message_id": number,
                "date": self.tick(),
                "edit_date": self.tick(),
                "chat": {"id": SUPPORT_GROUP, "type": "supergroup", "title": "g"},
                "from": {"id": POSTER, "is_bot": False, "first_name": "U", "username": "Support205"},
                "text": "بعد",
            },
        )
        self.assertEqual(len(self.issue.comments), 1)
        self.assertIn("بعد", self.issue.comments[0].body)


if __name__ == "__main__":
    unittest.main()
