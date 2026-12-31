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
from jira_telegram_bot.frameworks.scheduler.ap_scheduler_service import APSchedulerService
from jira_telegram_bot.frameworks.ticketing import ticketing_bot
from jira_telegram_bot.frameworks.ticketing.container import build_container
from jira_telegram_bot.frameworks.ticketing.review_schedule import ReviewSchedule
from jira_telegram_bot.frameworks.ticketing.ticketing_bot import TicketingBot
from jira_telegram_bot.settings.ticketing_settings import TicketingSettings
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TrackerUnavailable
from jira_telegram_bot.use_cases.ticketing.handle_command_use_case import ALIASES
from jira_telegram_bot.use_cases.ticketing.issue_draft import post_link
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
                "board_id": 38,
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
        self.assertIn("فعلا جواب نمی‌دهد", self.last["text"])
        self.assertEqual(self.tickets.by_issue("PARSCHAT-1").stage, TicketStage.REVIEW)

    async def test_command_for_another_bot_is_left_alone(self) -> None:
        await self.open_bug()
        await self.write(DEVELOPER, "/fixed@other_bot")
        self.assertEqual(self.messenger.sent, [])
        self.assertEqual(self.issue.comments, [])


class ScheduleTest(TicketingFlowTest):
    async def test_model_reads_both_steps_from_the_conversation(self) -> None:
        await self.open_bug()
        self.decisions.down = True
        await self.write(DEVELOPER, "نسخه جدید را گذاشتم و خطا رفت")
        await self.write(POSTER, "ممنون، الان درست کار می‌کند")
        self.decisions.down = False
        self.decisions.probability = 0.95
        await self.run_schedule()
        self.assertEqual(self.issue.status, "Backlog")
        buttons = next(m["buttons"] for m in self.messenger.sent if m["buttons"])
        await self.tap(DEVELOPER, buttons[0][1])
        self.assertEqual(self.issue.status, "Review")
        await self.run_schedule()
        self.assertEqual(self.issue.status, "Done")
        self.assertEqual(self.decisions.states[-1]["messages"], ["ممنون، الان درست کار می‌کند"])

    async def test_words_of_others_do_not_count_as_a_fix(self) -> None:
        await self.open_bug()
        self.decisions.probability = 0.99
        await self.write(STRANGER, "حل شد")
        await self.write(POSTER, "ممنون از پیگیری")
        await self.run_schedule()
        self.assertEqual(self.decisions.states, [])
        self.assertEqual(self.issue.status, "Backlog")

    async def test_unsure_answer_changes_nothing_and_is_not_asked_twice(self) -> None:
        await self.open_bug()
        await self.write(DEVELOPER, "دارم بررسی می‌کنم")
        self.decisions.probability = 0.84
        await self.run_schedule()
        asked = len(self.decisions.states)
        await self.run_schedule()
        self.assertEqual(len(self.decisions.states), asked)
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
        self.assertIn(f"{post_link(SUPPORT_CHANNEL, 100)}\">پیام کانال", self.last["text"])
        self.assertIn(f"{post_link(SUPPORT_GROUP, self.tickets.by_issue('PARSCHAT-1').thread_id)}\">PARSCHAT-1", self.last["text"])

    async def test_reminder_goes_to_the_thread_the_group_and_the_person(self) -> None:
        await self.open_bug()
        await self.post("مشکل تازه در پنل", message_id=200)
        await self.forward(message_id=200, group_message=20)
        first, second = self.tickets.by_issue("PARSCHAT-1"), self.tickets.by_issue("PARSCHAT-2")
        self.messenger.sent.clear()
        self.messenger.direct.clear()
        await self.run_schedule()
        replies = {message["reply_to"]: message["text"] for message in self.messenger.sent}
        self.assertEqual(set(replies), {first.thread_id, second.thread_id, None})
        self.assertEqual(len(self.messenger.sent), 3)
        self.assertIn("PARSCHAT-1", replies[first.thread_id])
        self.assertIn("@Devel", replies[first.thread_id])
        self.assertNotIn("PARSCHAT-2", replies[first.thread_id])
        self.assertIn("@Boss", replies[second.thread_id])
        self.assertIn(f"{post_link(SUPPORT_CHANNEL, 100)}\">پیام کانال", replies[first.thread_id])
        self.assertIn(f"{post_link(SUPPORT_CHANNEL, 200)}\">پیام کانال", replies[second.thread_id])
        [(person, text)] = self.messenger.direct
        self.assertIn(f"{post_link(SUPPORT_CHANNEL, 100)}\">پیام کانال", text)
        self.assertEqual(person, DEVELOPER)
        self.assertIn("PARSCHAT-1", text)
        self.assertNotIn("PARSCHAT-2", text)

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


class SayingSolvedTest(TicketingFlowTest):
    """«حل شد» and a thumbs up work like the commands."""

    ROOT, OWN = 7, 9000

    async def open_task(self) -> None:
        self.decisions.choices["issue_type"] = "Task"
        await self.post("راه‌اندازی ویجت")
        await self.forward()
        await self.write(DEVELOPER, "/assign")

    async def reaction(self, user: int, message_id: int, new: str = "👍", old: str = "", **extra: object) -> None:
        kinds = lambda emoji: [{"type": "emoji", "emoji": one} for one in emoji]
        await self.feed(
            message_reaction={
                "chat": {"id": SUPPORT_GROUP, "type": "supergroup", "title": "g"},
                "message_id": message_id,
                "date": self.tick(),
                "old_reaction": kinds(old),
                "new_reaction": kinds(new),
                **(extra or {"user": {"id": user, "is_bot": False, "first_name": "U", "username": HANDLES[user]}}),
            },
        )

    async def test_words_take_both_steps(self) -> None:
        await self.open_bug()
        await self.write(DEVELOPER, "حل شد")
        self.assertEqual(self.issue.status, "Backlog")
        await self.tap(DEVELOPER, self.last["buttons"][0][1])
        self.assertEqual(self.issue.status, "Review")
        await self.write(POSTER, "حل شد ممنون")
        self.assertEqual(self.issue.status, "Done")
        self.assertIn("/reopen", self.last["text"])

    async def test_emoji_messages_take_both_steps(self) -> None:
        await self.open_task()
        await self.write(DEVELOPER, "👍")
        self.assertEqual(self.issue.status, "Review")
        await self.write(POSTER, "🙏")
        self.assertEqual(self.issue.status, "Done")

    async def test_reactions_take_both_steps(self) -> None:
        await self.open_task()
        await self.reaction(DEVELOPER, self.ROOT)
        self.assertEqual(self.issue.status, "Review")
        await self.reaction(POSTER, self.OWN + len(self.messenger.sent), new="🙏")
        self.assertEqual(self.issue.status, "Done")

    async def test_reaction_on_a_message_of_the_thread(self) -> None:
        await self.open_task()
        asked = await self.write(POSTER, "چه خبر؟")
        await self.reaction(DEVELOPER, asked)
        self.assertEqual(self.issue.status, "Review")

    async def test_other_reactions_do_nothing(self) -> None:
        await self.open_task()
        self.messenger.sent.clear()
        await self.reaction(DEVELOPER, self.ROOT, new="👎")
        await self.reaction(DEVELOPER, self.ROOT, new="", old="👍")
        await self.reaction(DEVELOPER, self.ROOT, new="👍👎", old="👍")
        await self.reaction(DEVELOPER, 4321)
        await self.reaction(STRANGER, self.ROOT)
        await self.reaction(MANAGER, self.ROOT)
        await self.reaction(DEVELOPER, self.ROOT, actor_chat={"id": -1009, "type": "channel", "title": "x"})
        self.assertEqual((self.issue.status, self.messenger.sent), ("Backlog", []))

    async def test_poster_says_solved_before_a_fix_was_reported(self) -> None:
        await self.open_bug()
        await self.write(POSTER, "مشکل حل شد")
        self.assertEqual(self.issue.status, "Backlog")
        await self.tap(DEVELOPER, self.last["buttons"][0][1])
        self.assertEqual(self.issue.status, "Done")

    async def test_poster_takes_the_word_back_before_the_reason(self) -> None:
        await self.open_bug()
        await self.write(POSTER, "حل شد")
        buttons = self.last["buttons"]
        await self.write(POSTER, "نه، دوباره خطا داد")
        await self.tap(DEVELOPER, buttons[0][1])
        self.assertEqual(self.issue.status, "Review")

    async def test_thumbs_up_of_the_poster_only_answers_a_promise(self) -> None:
        await self.open_task()
        await self.write(DEVELOPER, "بررسی می‌کنم")
        await self.write(POSTER, "👍")
        await self.reaction(POSTER, self.ROOT)
        self.assertEqual(self.issue.status, "Backlog")

    async def test_thumbs_up_that_takes_the_ticket_is_not_a_fix(self) -> None:
        self.decisions.choices["issue_type"] = "Task"
        await self.post("راه‌اندازی ویجت")
        await self.forward()
        await self.write(DEVELOPER, "👍")
        self.assertEqual((self.issue.assignee, self.issue.status), ("dev", "Backlog"))

    async def test_assignee_who_is_a_manager_does_not_confirm_the_own_fix(self) -> None:
        self.decisions.choices["issue_type"] = "Task"
        await self.post("راه‌اندازی ویجت")
        await self.forward()
        await self.write(MANAGER, "/assign")
        await self.write(MANAGER, "حل شد")
        await self.write(MANAGER, "حل شد")
        await self.write(MANAGER, "👍")
        self.assertEqual(self.issue.status, "Review")

    async def test_question_and_doubt_are_left_to_the_model(self) -> None:
        await self.open_task()
        for text in ("حل شد؟", "حل شد ولی ورود هنوز خطا دارد"):
            await self.write(DEVELOPER, text)
            await self.write(POSTER, text)
        self.assertEqual(self.issue.status, "Backlog")

    async def test_longer_message_is_judged_at_once(self) -> None:
        await self.open_task()
        self.decisions.probability = 0.95
        await self.write(DEVELOPER, "نسخه جدید را گذاشتم و خطا دیگر رخ نمی‌دهد")
        self.assertEqual(self.issue.status, "Review")
        await self.write(POSTER, "امتحان کردم، کار می‌کند")
        self.assertEqual(self.issue.status, "Done")

    async def test_longer_message_of_the_poster_closes_an_open_ticket(self) -> None:
        await self.open_task()
        self.decisions.probability = 0.95
        await self.write(POSTER, "مشتری تماس گرفت و گفت مشکل ورودش حل شد")
        self.assertEqual(self.issue.status, "Done")

    async def test_jira_outage_is_told(self) -> None:
        await self.open_task()
        self.tracker.down = True
        await self.write(DEVELOPER, "حل شد")
        self.assertIn("فعلا جواب نمی‌دهد", self.last["text"])
        self.assertEqual(self.tickets.by_issue("PARSCHAT-1").stage, TicketStage.OPEN)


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


class SprintTest(TicketingFlowTest):
    async def test_new_ticket_joins_the_active_sprint_once(self) -> None:
        await self.post(BUG_TEXT)
        await self.bot.sync_job()
        self.assertEqual(self.tracker.planned, [("PARSCHAT-1", 38, "S-1")])

    async def test_ticket_between_two_sprints_joins_the_next(self) -> None:
        self.tracker.sprint = None
        await self.post(BUG_TEXT)
        await self.bot.sync_job()
        self.tracker.sprint = "S-2"
        await self.bot.sync_job()
        await self.bot.sync_job()
        self.assertEqual(self.tracker.planned, [("PARSCHAT-1", 38, "S-2")])

    async def test_sprint_trouble_does_not_lose_the_ticket(self) -> None:
        for error, attempts in ((TrackerUnavailable("504"), 2), (ValueError("400"), 1)):
            message = 100 + attempts
            with patch.object(self.tracker, "add_to_active_sprint", new=AsyncMock(side_effect=error)) as add:
                await self.post(BUG_TEXT, message_id=message)
                await self.forward(message_id=message, group_message=message)
                self.assertIn("تیکت ثبت شد", self.last["text"])
                await self.bot.sync_job()
                self.assertEqual(add.await_count, attempts)
            await self.bot.sync_job()

    async def test_channel_without_a_board_uses_the_backlog(self) -> None:
        await self.post(BUG_TEXT, channel=SOCIAL_CHANNEL)
        self.assertEqual(len(self.tracker.drafts), 1)
        self.assertEqual(self.tracker.planned, [])


class EstimateTest(TicketingFlowTest):
    @property
    def ticket(self):
        return self.tickets.by_issue("PARSCHAT-1")

    async def promise(self, text: str = "تا ۲ ساعت دیگه درست میشه") -> None:
        await self.open_bug()
        self.clock = datetime.now(timezone.utc) - timedelta(minutes=5)
        self.decisions.probability = 0.95
        self.decisions.answers["done"] = 0.0
        await self.write(DEVELOPER, text)

    def come_due(self) -> None:
        self.tickets.update(self.ticket, estimate_at=datetime.now(timezone.utc) - timedelta(minutes=1))

    async def test_promise_is_kept_repeated_and_notified_once(self) -> None:
        await self.promise()
        left = self.ticket.estimate_at - datetime.now(timezone.utc)
        self.assertAlmostEqual(left.total_seconds(), 7200, delta=60)
        self.assertIn("زمان تخمینی", self.last["text"])
        await self.bot.sync_job()
        self.messenger.sent.clear()
        self.messenger.direct.clear()
        self.come_due()
        await self.bot.sync_job()
        await self.bot.sync_job()
        self.assertEqual(len(self.messenger.sent), 1)
        self.assertIn("@Devel", self.last["text"])
        self.assertEqual([number for number, _ in self.messenger.direct], [DEVELOPER])
        for text in (self.last["text"], self.messenger.direct[0][1]):
            self.assertIn(f"{post_link(SUPPORT_CHANNEL, 100)}\">پیام کانال", text)

    async def test_promise_is_the_due_date_in_jira(self) -> None:
        await self.promise("فردا درست میشه")
        expected = self.ticket.estimate_at.date().isoformat()
        self.assertEqual(self.issue.due_date, expected)
        self.assertLess(abs(self.tracker.given[0] - self.clock), timedelta(seconds=2))
        self.messenger.sent.clear()
        await self.bot.sync_job()
        self.assertEqual(self.messenger.sent, [])

    async def test_due_date_waits_while_jira_is_down(self) -> None:
        await self.open_bug()
        self.clock = datetime.now(timezone.utc) - timedelta(minutes=5)
        self.decisions.probability = 0.95
        self.decisions.answers["done"] = 0.0
        self.tracker.down = True
        await self.write(DEVELOPER, "فردا درست میشه")
        self.assertIn("زمان تخمینی", self.last["text"])
        first = self.ticket.estimate_given_at
        self.assertLess(abs(first - self.clock), timedelta(seconds=2))
        self.clock += timedelta(minutes=3)
        await self.write(DEVELOPER, "نه، پس فردا درست میشه")
        self.tracker.down = False
        self.decisions.probability = 0
        await self.bot.sync_job()
        self.assertEqual(self.tracker.given, [first])
        self.assertEqual(self.issue.due_date, self.ticket.estimate_at.date().isoformat())
        self.assertIsNone(self.ticket.pending_due_date)
        self.assertEqual(len(self.issue.comments), 2)

    async def test_refused_due_date_is_reported_once(self) -> None:
        self.tracker.refuses_dates = True
        await self.promise()
        self.assertIn("سررسید را نپذیرفت", self.last["text"])
        self.messenger.sent.clear()
        await self.bot.sync_job()
        self.assertEqual(self.messenger.sent, [])
        self.assertIsNotNone(self.ticket.estimate_at)

    async def test_promise_is_answered_before_the_comment(self) -> None:
        await self.open_bug()
        self.clock = datetime.now(timezone.utc) - timedelta(minutes=5)
        self.decisions.probability = 0.95
        self.messenger.sent.clear()
        answered = []
        comment = self.tracker.add_comment

        async def slow(issue_key, body):
            answered.append(len(self.messenger.sent))
            return await comment(issue_key, body)

        with patch.object(self.tracker, "add_comment", new=slow):
            await self.write(DEVELOPER, "فردا درست میشه")
        self.assertEqual(answered, [1])

    async def test_no_reminder_before_the_promised_time(self) -> None:
        await self.promise("فردا درست میشه")
        self.decisions.probability = 0
        self.messenger.sent.clear()
        with patch.object(self.container[TicketRouting].channels[0], "remind_after_hours", 0):
            await self.run_schedule()
            self.assertEqual(self.messenger.sent, [])
            self.come_due()
            await self.run_schedule()
        self.assertIn("@Devel", self.last["text"])

    async def test_only_the_assignees_promise_counts(self) -> None:
        await self.open_bug()
        self.decisions.probability = 0.95
        await self.write(POSTER, "تا ۲ ساعت دیگه لازم داریم")
        self.assertIsNone(self.ticket.estimate_at)
        self.decisions.probability = 0.55
        await self.write(DEVELOPER, "۳ ساعت روی این کار کردم")
        self.assertIsNone(self.ticket.estimate_at)

    async def test_eta_command(self) -> None:
        await self.open_bug()
        self.clock = datetime.now(timezone.utc) - timedelta(minutes=5)
        await self.write(POSTER, "/eta ۲ ساعت دیگه")
        await self.write(DEVELOPER, "/eta به زودی")
        self.assertIsNone(self.ticket.estimate_at)
        await self.write(DEVELOPER, "/eta ۲ روز دیگه")
        self.assertIsNotNone(self.ticket.estimate_at)
        await self.write(MANAGER, "/assign")
        self.assertIsNone(self.ticket.estimate_at)

    async def test_fixed_ticket_forgets_the_promise(self) -> None:
        await self.promise()
        await self.write(DEVELOPER, "/fixed")
        await self.tap(DEVELOPER, self.last["buttons"][0][1])
        self.assertIsNone(self.ticket.estimate_at)

    async def test_fresh_report_silences_the_hourly_reminder(self) -> None:
        await self.open_bug()
        await self.run_schedule()
        self.assertIn("@Devel", self.last["text"])
        self.messenger.sent.clear()
        self.clock = datetime.now(timezone.utc) - timedelta(minutes=30)
        await self.write(DEVELOPER, "دارم بررسی می‌کنم")
        await self.run_schedule()
        self.assertEqual(self.messenger.sent, [])


class QuestionTest(TicketingFlowTest):
    @property
    def ticket(self):
        return self.tickets.by_issue("PARSCHAT-1")

    async def ask(self) -> None:
        await self.open_bug()
        self.decisions.answers["waiting"] = 0.9
        await self.write(DEVELOPER, "رمز اشتباه است، دوباره بپرسید")

    async def test_poster_is_reminded_while_the_assignee_waits(self) -> None:
        await self.ask()
        await self.run_schedule()
        self.assertIn("@Support205", self.last["text"])
        self.assertNotIn("@Devel", self.last["text"])
        self.assertIn("منتظر پاسخ", self.last["text"])

    async def test_answer_hands_the_reminder_back(self) -> None:
        await self.ask()
        await self.write(STRANGER, "رمز تازه را فرستادم")
        self.assertIsNone(self.ticket.waiting_since)
        await self.run_schedule()
        self.assertIn("@Devel", self.last["text"])

    async def test_colleague_does_not_answer_for_support(self) -> None:
        await self.ask()
        await self.write(MANAGER, "من هم همین را دیدم")
        self.assertIsNotNone(self.ticket.waiting_since)

    async def test_assignee_who_goes_on_waits_no_longer(self) -> None:
        await self.ask()
        self.decisions.answers["waiting"] = 0.1
        await self.write(DEVELOPER, "پیدا کردم، لازم نیست")
        self.assertIsNone(self.ticket.waiting_since)

    async def test_question_missed_during_an_outage_is_found_by_the_schedule(self) -> None:
        await self.open_bug()
        self.decisions.down = True
        await self.write(DEVELOPER, "رمز اشتباه است، دوباره بپرسید")
        self.decisions.down = False
        self.decisions.answers["waiting"] = 0.9
        await self.run_schedule()
        self.assertIn("@Support205", self.last["text"])
        asked = len(self.decisions.states)
        await self.run_schedule()
        self.assertEqual(len(self.decisions.states), asked)


class JobsTest(TicketingFlowTest):
    async def test_start_schedules_the_sync_and_every_enabled_channel(self) -> None:
        info = AsyncMock(return_value=WebhookInfo(url="", has_custom_certificate=False, pending_update_count=0))
        menu, removed = AsyncMock(side_effect=[TimedOut(), None, None]), AsyncMock()
        self.bot._menu_published = False
        with (
            patch.object(Bot, "get_webhook_info", new=info),
            patch.object(Bot, "set_my_commands", new=menu),
            patch.object(Bot, "delete_my_commands", new=removed),
        ):
            await self.bot.start_jobs(self.bot.application)
            await self.bot.sync_job()
            await self.bot.sync_job()
        self.assertEqual(menu.await_count, 3)
        self.assertTrue({name for call in menu.call_args_list for name, _ in call.kwargs["commands"]} <= set(ALIASES))
        scopes = [call.kwargs["scope"].type for call in menu.call_args_list[1:]]
        self.assertEqual(scopes, ["all_group_chats", "all_private_chats"])
        jobs = {job.id: job.next_run_time for job in self.bot._scheduler._scheduler.get_jobs()}
        await self.bot.stop_jobs(self.bot.application)
        self.assertEqual(set(jobs), {"ticketing-sync", "ticketing-review-support", "ticketing-review-social"})
        run = jobs["ticketing-review-support"]
        self.assertIn(run.hour, range(9, 19))
        self.assertNotEqual(run.strftime("%a"), "Fri")


class EditedPostTest(TicketingFlowTest):
    async def edit(self, text: str, message_id: int = 100, **extra: object) -> None:
        body = {"text": text} if "photo" not in extra else {"caption": text}
        await self.feed(
            edited_channel_post={
                "message_id": message_id,
                "date": self.tick(),
                "edit_date": self.tick(),
                "chat": {"id": SUPPORT_CHANNEL, "type": "channel", "title": "c"},
                **body,
                **extra,
            },
        )

    @staticmethod
    def photo(name: str) -> dict:
        size = {"file_id": name, "file_unique_id": name, "width": 1, "height": 1}
        return {"media_group_id": "g", "photo": [size]}

    async def test_edit_updates_the_issue_and_tells_the_thread(self) -> None:
        await self.open_bug()
        await self.edit("#BUG\nدکمه خرید کار نمی‌کند")
        self.assertEqual(self.issue.summary, "دکمه خرید کار نمی‌کند")
        self.assertIn("دکمه خرید", self.tracker.drafts[0].description)
        self.assertEqual(len(self.messenger.sent), 1)
        await self.edit("#BUG\nدکمه خرید کار نمی‌کند")
        await self.bot.sync_job()
        self.assertEqual(len(self.messenger.sent), 1)

    async def test_description_changed_in_jira_is_not_overwritten(self) -> None:
        await self.open_bug()
        self.tracker.rewritten = True
        await self.edit("متن تازه پست")
        self.assertIn("متن تازه پست", self.issue.comments[-1].body)
        self.assertEqual(self.issue.summary, "ویجت پشتیبانی پنل فعال نیست")

    async def test_text_moved_to_the_second_photo_moves_the_thread(self) -> None:
        with patch.object(ticketing_bot, "ALBUM_WAIT_SECONDS", 0.01):
            await self.post("#BUG\nمتن اول پست", message_id=100, **self.photo("a"))
            await self.post("", message_id=101, **self.photo("b"))
            await asyncio.sleep(0.1)
        await self.forward(message_id=100, group_message=7)
        await self.forward(message_id=101, group_message=8)
        self.messenger.sent.clear()
        await self.edit("#BUG\nمتن دوم پست", message_id=101, **self.photo("b"))
        self.assertEqual(self.last["reply_to"], 8)
        self.assertIn("PARSCHAT-1", self.last["text"])
        self.assertEqual(self.issue.summary, "متن دوم پست")
        self.assertIn("/101\n", self.tracker.drafts[0].description)
        await self.write(DEVELOPER, "/assign", thread=8)
        self.assertEqual(self.last["reply_to"], 8)

    async def test_edit_while_the_album_is_collected(self) -> None:
        with patch.object(ticketing_bot, "ALBUM_WAIT_SECONDS", 0.05):
            await self.post("متن اول پست", message_id=100, **self.photo("a"))
            await self.edit("متن دوم پست", message_id=100, **self.photo("a"))
            await asyncio.sleep(0.15)
        self.assertEqual(self.tracker.drafts[0].summary, "متن دوم پست")

    async def test_edit_before_jira_answered(self) -> None:
        self.tracker.down = True
        await self.post("متن اول پست")
        await self.edit("متن دوم پست")
        self.tracker.down = False
        await self.bot.sync_job()
        self.assertEqual(self.tracker.drafts[0].summary, "متن دوم پست")


class AnonymousAdminTest(TicketingFlowTest):
    AS_GROUP = {"sender_chat": {"id": SUPPORT_GROUP, "type": "supergroup", "title": "g"}}

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.container[TicketRouting].channels[0].anonymous_admin = "boss"
        await self.post(BUG_TEXT)
        await self.forward()
        self.messenger.sent.clear()

    async def test_assign_command_written_as_the_group(self) -> None:
        await self.write(STRANGER, "/assign@ticket_bot @Devel", **self.AS_GROUP)
        self.assertEqual(self.issue.assignee, "dev")

    async def test_mention_written_as_the_group(self) -> None:
        await self.write(STRANGER, "@Devel", **self.AS_GROUP)
        self.assertEqual(self.issue.assignee, "dev")
        self.assertIn("[~boss]", self.issue.comments[0].body)

    async def test_writing_as_another_channel_gives_no_rights(self) -> None:
        other = {"sender_chat": {"id": -1077, "type": "channel", "title": "x"}}
        await self.write(STRANGER, "/assign @Devel", **other)
        self.assertIsNone(self.issue.assignee)


class JiraOutageTest(TicketingFlowTest):
    async def test_comment_and_assignment_wait_for_jira(self) -> None:
        await self.post(BUG_TEXT)
        await self.forward()
        self.messenger.sent.clear()
        self.tracker.down = True
        await self.write(POSTER, "لطفا پیگیری کنید @Devel")
        await self.bot.sync_job()
        await self.bot.sync_job()
        self.assertEqual(len(self.messenger.sent), 1)
        self.assertIn("به محض وصل شدن", self.last["text"])
        self.tracker.down = False
        await self.bot.sync_job()
        await self.bot.sync_job()
        self.assertEqual(self.issue.assignee, "dev")
        self.assertEqual(len(self.issue.comments), 1)
        self.assertIn("سپرده شد", self.last["text"])
        self.assertEqual(len(self.messenger.sent), 2)

    async def test_comment_whose_answer_was_lost_is_not_doubled(self) -> None:
        await self.open_bug()
        original = self.tracker.add_comment

        async def added_but_timed_out(issue_key, body):
            await original(issue_key, body)
            raise TrackerUnavailable("504")

        self.tracker.add_comment = added_but_timed_out
        await self.write(POSTER, "یک توضیح")
        self.tracker.add_comment = original
        await self.bot.sync_job()
        self.assertEqual(len(self.issue.comments), 1)

    async def test_refused_comment_does_not_block_the_rest(self) -> None:
        await self.open_bug()
        self.tracker.down = True
        await self.write(POSTER, "اول")
        await self.write(POSTER, "دوم")
        self.tracker.down = False
        original = self.tracker.add_comment

        async def refuses_first(issue_key, body):
            if "اول" in body:
                raise ValueError("400")
            return await original(issue_key, body)

        self.tracker.add_comment = refuses_first
        await self.bot.sync_job()
        await self.bot.sync_job()
        self.assertEqual(len(self.issue.comments), 1)
        self.assertEqual(self.tickets.pending_comments(), [])

    async def test_reminder_is_sent_while_jira_is_down(self) -> None:
        await self.open_bug()
        self.tracker.down = True
        await self.run_schedule()
        self.assertIn("@Devel", self.last["text"])


class ChannelReplyTest(TicketingFlowTest):
    async def reply(self, text: str, message_id: int = 101, to: int = 100, kind: str = "channel_post") -> None:
        chat = {"id": SUPPORT_CHANNEL, "type": "channel", "title": "c"}
        await self.feed(
            **{
                kind: {
                    "message_id": message_id,
                    "date": self.tick(),
                    "edit_date": self.tick(),
                    "chat": chat,
                    "sender_chat": chat,
                    "from": {"id": DEVELOPER, "is_bot": False, "first_name": "D", "username": "Devel"},
                    "reply_to_message": {"message_id": to, "date": 1, "chat": chat, "text": "x"},
                    "text": text,
                },
            },
        )

    async def test_reply_is_a_comment_and_an_answer(self) -> None:
        await self.post(BUG_TEXT)
        await self.forward()
        await self.reply("رمز کاربر اشتباه است")
        await self.reply("رمز کاربر اشتباه است")
        self.assertEqual(len(self.tracker.drafts), 1)
        self.assertEqual(len(self.issue.comments), 1)
        self.assertIn("[~dev]", self.issue.comments[0].body)
        self.assertEqual(self.issue.assignee, "dev")

    async def test_thread_and_replies_of_a_reply_lead_to_the_ticket(self) -> None:
        await self.post(BUG_TEXT)
        await self.reply("اول")
        await self.reply("دوم", message_id=102, to=101)
        await self.forward(message_id=101, group_message=9)
        await self.write(POSTER, "سوم", thread=9)
        self.assertEqual(len(self.issue.comments), 3)

    async def test_edited_reply_changes_its_comment_not_the_ticket(self) -> None:
        await self.post(BUG_TEXT)
        await self.reply("قبل")
        await self.reply("بعد", kind="edited_channel_post")
        self.assertIn("بعد", self.issue.comments[0].body)
        self.assertEqual(self.issue.summary, "ویجت پشتیبانی پنل فعال نیست")

    async def test_edited_reply_without_a_record_leaves_the_ticket_alone(self) -> None:
        await self.post(BUG_TEXT)
        await self.forward()
        before = self.tickets.by_issue("PARSCHAT-1")
        self.tickets.join_post(before, 101)
        await self.forward(message_id=101, group_message=9)
        await self.reply("متن دیگر", kind="edited_channel_post")
        self.assertEqual(self.tickets.by_issue("PARSCHAT-1"), before)
        self.assertEqual(self.issue.summary, "ویجت پشتیبانی پنل فعال نیست")

    async def test_reply_to_an_unknown_post_is_a_ticket(self) -> None:
        await self.reply("خطای تازه در پنل", to=55)
        self.assertEqual(len(self.tracker.drafts), 1)

    async def test_reply_before_the_issue_exists_is_kept(self) -> None:
        self.tracker.down = True
        await self.post(BUG_TEXT)
        await self.reply("جواب")
        self.tracker.down = False
        await self.bot.sync_job()
        self.assertEqual(len(self.issue.comments), 1)


class RepeatTest(TicketingFlowTest):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.schedule = self.container[ReviewSchedule]
        self.channel = self.container[TicketRouting].channels[0]
        self.planned = []

        async def once(job, run_at, name):
            self.planned.append((job, run_at - datetime.now(timezone.utc)))

        self.container[APSchedulerService].schedule_once = once
        await self.open_bug()

    async def test_undelivered_reminder_is_sent_15_minutes_later(self) -> None:
        with patch.object(self.messenger, "send", new=AsyncMock(return_value=None)):
            await self.schedule.run(self.channel)
        job, delay = self.planned.pop()
        self.assertAlmostEqual(delay.total_seconds(), 900, delta=5)
        self.assertEqual(self.messenger.sent, [])
        await job()
        self.assertEqual(len(self.messenger.sent), 2)
        self.assertEqual(self.planned, [])

    async def test_only_the_lost_part_is_sent_again(self) -> None:
        self.messenger.direct.clear()
        send = self.messenger.send

        async def loses_the_list(chat_id, text, reply_to=None, buttons=()):
            return bool(reply_to) and await send(chat_id, text, reply_to, buttons)

        with patch.object(self.messenger, "send", new=loses_the_list):
            await self.schedule.run(self.channel)
        self.assertEqual(len(self.messenger.sent), 1)
        await self.planned.pop()[0]()
        self.assertEqual([bool(message["reply_to"]) for message in self.messenger.sent], [True, False])
        self.assertEqual(len(self.messenger.direct), 1)
        self.assertEqual(self.planned, [])

    async def test_person_who_never_started_the_bot_causes_no_repeat(self) -> None:
        with patch.object(self.messenger, "send_direct", new=AsyncMock(return_value=False)):
            await self.schedule.run(self.channel)
        self.assertEqual(self.planned, [])

    async def test_delivered_reminder_is_not_repeated_with_the_rest(self) -> None:
        self.tracker.down = True
        await self.schedule.run(self.channel)
        self.assertEqual(len(self.messenger.sent), 2)
        self.tracker.down = False
        await self.planned.pop()[0]()
        self.assertEqual(len(self.messenger.sent), 2)
        self.assertEqual(self.planned, [])

    async def test_gives_up_after_four_repeats(self) -> None:
        self.tracker.down = True
        await self.schedule.run(self.channel)
        repeats = 0
        while self.planned:
            repeats += 1
            await self.planned.pop()[0]()
        self.assertEqual(repeats, 4)
        self.assertEqual(len(self.messenger.sent), 2)

    async def test_unexpected_error_is_repeated_too(self) -> None:
        with patch.object(self.tickets, "unresolved", side_effect=OSError("disk")):
            await self.schedule.run(self.channel)
        self.assertEqual(len(self.planned), 1)

    async def test_run_missed_while_the_bot_was_off(self) -> None:
        now = datetime(2026, 12, 30, 9, 20, tzinfo=timezone.utc)
        self.assertFalse(self.schedule._missed(self.channel, now))
        self.tickets.set_last_run(SUPPORT_CHANNEL, now - timedelta(minutes=80))
        self.assertTrue(self.schedule._missed(self.channel, now))
        self.tickets.set_last_run(SUPPORT_CHANNEL, now - timedelta(minutes=50))
        self.assertFalse(self.schedule._missed(self.channel, now))
        friday = datetime(2027, 1, 1, 9, 20, tzinfo=timezone.utc)
        self.assertFalse(self.schedule._missed(self.channel, friday))


class PrivateChatTest(TicketingFlowTest):
    async def ask(self, text: str, writer: int) -> str:
        with patch.object(Bot, "send_message", new=AsyncMock()) as answer:
            await self.feed(
                message={
                    "message_id": 1,
                    "date": self.tick(),
                    "chat": {"id": writer, "type": "private", "first_name": "S"},
                    "from": {"id": writer, "is_bot": False, "first_name": "S"},
                    "text": text,
                },
            )
        answer.assert_awaited_once()
        return answer.call_args.kwargs["text"]

    async def test_start_is_answered_and_creates_nothing(self) -> None:
        self.assertIn("/open", await self.ask("/start", POSTER))
        self.assertIn("/fixed", await self.ask("/help", POSTER))
        self.assertEqual(self.tracker.drafts, [])

    async def test_open_lists_only_what_waits_for_the_writer(self) -> None:
        await self.open_bug()
        self.assertIn("PARSCHAT-1", await self.ask("/open", DEVELOPER))
        self.assertNotIn("PARSCHAT-1", await self.ask("/open", POSTER))
        self.assertIn("فهرست اعضا نیست", await self.ask("/open", STRANGER))
        await self.write(DEVELOPER, "/fixed")
        await self.tap(DEVELOPER, self.last["buttons"][0][1])
        self.assertNotIn("PARSCHAT-1", await self.ask("/open", DEVELOPER))
        self.assertIn("PARSCHAT-1", await self.ask("/open@ticket_bot", POSTER))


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
