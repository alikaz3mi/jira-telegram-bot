"""Wire formats and configuration rules."""

from __future__ import annotations

import asyncio
import json
import re
import unittest
from datetime import datetime
from datetime import timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from urllib.parse import parse_qs

import httpx
from jira import JIRAError
from pydantic import ValidationError
from telegram.error import BadRequest
from telegram.error import Forbidden
from telegram.error import TimedOut

from jira_telegram_bot import DEFAULT_PATH
from jira_telegram_bot.adapters.ticketing.channel_file import load_routing
from jira_telegram_bot.adapters.ticketing.decisions.fallback_decision_model import FallbackDecisionModel
from jira_telegram_bot.adapters.ticketing.decisions.jev_route import JevRoute
from jira_telegram_bot.adapters.ticketing.decisions.openai_route import OpenAIRoute
from jira_telegram_bot.adapters.ticketing.jira_issue_tracker import JiraIssueTracker
from jira_telegram_bot.adapters.ticketing.jira_issue_tracker import ROOT_CAUSE
from jira_telegram_bot.adapters.ticketing.jira_issue_tracker import TARGET_END
from jira_telegram_bot.adapters.ticketing import telegram_messenger
from jira_telegram_bot.adapters.ticketing.telegram_messenger import TelegramMessenger
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import IssueDraft
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import QuestionKind
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.frameworks.ticketing.container import build_application
from jira_telegram_bot.frameworks.ticketing.container import build_routes
from jira_telegram_bot.settings.ticketing_settings import TicketingSettings
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueRejected
from jira_telegram_bot.use_cases.interfaces.ticketing import TrackerUnavailable
from jira_telegram_bot.use_cases.interfaces.ticketing import TransitionUnavailable
from jira_telegram_bot.use_cases.ticketing.post_text import hide_passwords
from jira_telegram_bot.use_cases.ticketing.resolved_words import is_approving_emoji
from jira_telegram_bot.use_cases.ticketing.resolved_words import says_resolved
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread
from jira_telegram_bot.utils.paced_transport import PacedTransport

QUESTIONS = {
    "kind": DecisionQuestion(kind=QuestionKind.CHOICE, instructions="?", options={"Bug": "b", "Task": "t"}),
    "done": DecisionQuestion(kind=QuestionKind.YES_NO, instructions="?", options={"true": "y", "false": "n"}),
}
JEV_ANSWER = {
    "answers": {
        "kind": {"type": "choice", "choice": "Bug", "confidence": 0.9, "probabilities": {"Bug": 0.95, "Task": 0.05}},
        "done": {"type": "noul", "noul": 0.7},
    },
}
OPENAI_ANSWER = {
    "answers": [
        {"type": "choice", "name": "kind", "choice": "Bug", "confidence": 0.9},
        {"type": "predicate", "name": "done", "probability": 0.7},
    ],
}


class DecisionRouteTest(unittest.IsolatedAsyncioTestCase):
    def route(self, kind, name, status=200, body=None):
        def answer(request: httpx.Request) -> httpx.Response:
            self.requests.append((name, request.url.path, json.loads(request.content)))
            return httpx.Response(status, json=body)

        client = httpx.AsyncClient(base_url="https://host/v1", transport=httpx.MockTransport(answer))
        return kind(name, "model", client)

    def setUp(self) -> None:
        self.requests = []

    async def test_jev_format(self) -> None:
        decision = await self.route(JevRoute, "gapgpt", body=JEV_ANSWER).decide({"message": "x"}, QUESTIONS)
        self.assertEqual((decision.answers["kind"].choice, decision.answers["done"].confidence), ("Bug", 0.7))
        _, path, body = self.requests[0]
        self.assertEqual(path, "/v1/systemone")
        self.assertEqual(body["questions"]["done"]["type"], "noul")
        self.assertEqual(body["questions"]["kind"]["criteria"], {"Bug": "b", "Task": "t"})

    async def test_openai_format(self) -> None:
        decision = await self.route(OpenAIRoute, "openai", body=OPENAI_ANSWER).decide({"message": "x"}, QUESTIONS)
        self.assertEqual((decision.answers["kind"].choice, decision.answers["done"].confidence), ("Bug", 0.7))
        _, path, body = self.requests[0]
        self.assertEqual(path, "/v1/decisions")
        self.assertEqual([question["type"] for question in body["questions"]], ["choice", "predicate"])

    async def test_falls_back_in_order(self) -> None:
        refused = {"answers": {"kind": {"type": "refusal"}, "done": {"type": "noul", "noul": 1}}}
        model = FallbackDecisionModel(
            [
                self.route(JevRoute, "gapgpt", status=402, body={}),
                self.route(JevRoute, "openrouter", body=refused),
                self.route(OpenAIRoute, "openai", body=OPENAI_ANSWER),
            ],
        )
        decision = await model.decide({}, QUESTIONS)
        self.assertEqual(decision.route, "openai")
        self.assertEqual([request[0] for request in self.requests], ["gapgpt", "openrouter", "openai"])

    async def test_no_answer_is_an_error(self) -> None:
        invented = {"answers": {**JEV_ANSWER["answers"], "kind": {"type": "choice", "choice": "Epic"}}}
        for routes in ([], [self.route(JevRoute, "gapgpt", body=invented)], [self.route(JevRoute, "g", body=[])]):
            with self.assertRaises(DecisionError):
                await FallbackDecisionModel(routes).decide({}, QUESTIONS)

    def test_routes_without_a_key_are_skipped(self) -> None:
        settings = TicketingSettings(_env_file=None, gapgpt_api_key="a", ticketing_openai_api_key="b")
        self.assertEqual([route.name for route in build_routes(settings)], ["gapgpt", "openai"])


class JiraIssueTrackerTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.client = MagicMock()
        self.tracker = JiraIssueTracker(self.client, "https://jira.example/")

    async def test_moves_by_target_status_not_transition_name(self) -> None:
        self.client.transitions.return_value = [
            {"id": "11", "name": "Review", "to": {"name": "Backlog"}},
            {"id": "111", "name": "QC", "to": {"name": "Review"}},
        ]
        self.assertEqual(await self.tracker.move("P-1", ["Review"]), "Review")
        self.client.transition_issue.assert_called_once_with("P-1", "111")
        with self.assertRaises(TransitionUnavailable):
            await self.tracker.move("P-1", ["Done"])

    async def test_reads_reasons_offered_on_the_issue(self) -> None:
        self.client.editmeta.return_value = {
            "fields": {ROOT_CAUSE: {"allowedValues": [{"id": "10309", "value": "Unknown"}]}},
        }
        self.assertEqual(await self.tracker.root_causes("P-1"), {"10309": "Unknown"})
        self.client.editmeta.return_value = {"fields": {}}
        self.assertEqual(await self.tracker.root_causes("P-1"), {})

    async def test_due_date_fills_target_end_only_where_it_exists(self) -> None:
        for offered in (["duedate", TARGET_END], ["duedate"]):
            self.client.editmeta.return_value = {"fields": dict.fromkeys(offered, {})}
            await self.tracker.set_due_date("P-1", "2027-01-02")
            update = self.client.issue.return_value.update
            update.assert_called_with(fields=dict.fromkeys(offered, "2027-01-02"), update=None)

    async def test_due_date_keeps_when_it_was_given(self) -> None:
        given_at = datetime(2027, 1, 1, 12, 5, tzinfo=timezone.utc)
        note = {"comment": [{"add": {"body": "h6. Ticket bot: fix time given at 2027-01-01T12:05:00.000+0000"}}]}
        for offered, expected in ((["duedate", "comment"], note), (["duedate"], None)):
            self.client.editmeta.return_value = {"fields": dict.fromkeys(offered, {})}
            await self.tracker.set_due_date("P-1", "2027-01-02", given_at)
            update = self.client.issue.return_value.update
            update.assert_called_with(fields={"duedate": "2027-01-02"}, update=expected)

    async def test_only_the_active_sprint_of_the_board_itself(self) -> None:
        sprints = [(9, 48, "S-A"), (7, 38, "S-A"), (5, 38, "old")]
        self.client.sprints.return_value = [
            SimpleNamespace(id=number, originBoardId=board, name=name) for number, board, name in sprints
        ]
        self.assertEqual(await self.tracker.add_to_active_sprint("P-1", 38), "S-A")
        self.client.sprints.assert_called_once_with(38, state="active", maxResults=False)
        self.client.add_issues_to_sprint.assert_called_once_with(7, ["P-1"])
        self.assertIsNone(await self.tracker.add_to_active_sprint("P-1", 39))
        self.client.add_issues_to_sprint.assert_called_once()

    async def test_revise_keeps_what_people_changed(self) -> None:
        def draft(text: str) -> IssueDraft:
            return IssueDraft(
                project_key="P",
                issue_type="Bug",
                summary=text,
                description=f"{text}\n\nlink",
                labels=["telegram-issue", f"#{text}"],
                source_link="l",
                posted_at=datetime.now(timezone.utc),
            )

        issue = MagicMock()
        issue.fields = SimpleNamespace(summary="by hand", description="old \r\n\r\nlink", labels=["#old", "vip"])
        self.client.issue.return_value = issue
        self.tracker.get = AsyncMock()
        await self.tracker.revise("P-1", draft("old"), draft("new"))
        fields = issue.update.call_args.kwargs["fields"]
        self.assertEqual(fields, {"description": "new\n\nlink", "labels": ["telegram-issue", "#new", "vip"]})
        issue.fields.description = "rewritten"
        self.assertIsNone(await self.tracker.revise("P-1", draft("old"), draft("new")))
        issue.update.assert_called_once()

    async def test_unknown_reporter_does_not_lose_the_ticket(self) -> None:
        response = SimpleNamespace(text='{"errors":{"reporter":"not a user"}}', headers={})
        fields = SimpleNamespace(
            summary="s",
            issuetype=SimpleNamespace(name="Bug"),
            status=SimpleNamespace(name="Backlog", statusCategory=SimpleNamespace(key="new")),
            assignee=None,
            duedate=None,
        )
        self.client.create_issue.side_effect = [JIRAError(status_code=400, response=response), SimpleNamespace(key="P-1")]
        self.client.issue.return_value = SimpleNamespace(key="P-1", fields=fields)
        draft = IssueDraft(
            project_key="P",
            issue_type="Bug",
            summary="s",
            description="d",
            labels=["a"],
            reporter="gone",
            source_link="l",
            posted_at=datetime.now(timezone.utc),
        )
        self.assertEqual((await self.tracker.create(draft)).key, "P-1")
        self.assertNotIn("reporter", self.client.create_issue.call_args.kwargs["fields"])
        summary = SimpleNamespace(text='{"errors":{"summary":"required"}}', headers={})
        self.client.create_issue.side_effect = JIRAError(status_code=400, response=summary)
        with self.assertRaises(IssueRejected):
            await self.tracker.create(draft)
        self.client.create_issue.side_effect = JIRAError(status_code=504)
        with self.assertRaises(TrackerUnavailable):
            await self.tracker.create(draft)


class HidePasswordsTest(unittest.TestCase):
    def test_passwords_are_replaced(self) -> None:
        for text, secret in (
            ("a@b.com\nabcdefgh", "abcdefgh"),
            ("a@b.com\nP@ss.w0rd!", "P@ss.w0rd!"),
            ("رمز: abcd", "abcd"),
            ("رمز عبور ab12", "ab12"),
            ("password=hunter", "hunter"),
            ("@Perang@12345", "12345"),
            ("834Y9H8fXBxJzi2", "834Y9H8fXBxJzi2"),
        ):
            self.assertNotIn(secret, hide_passwords(text), text)

    def test_what_developers_need_stays(self) -> None:
        for text in (
            "user12@gmail.com",
            "https://panel.example.com/bot/4719?x=1",
            "a@b.com\nhttps://remowin.com/",
            "shop24.ir/products/12",
            "PARSCHAT-6649",
            "@mersad_esalati @Alirezanasim_1991",
            "#ID4719",
            "3f2c1a44-9b7e-4c1d-8a55-0123456789ab",
            "صفحه رمز عبور باز نمی‌شود",
            "password reset page is broken",
            "خطای 503 در پنل",
        ):
            self.assertEqual(hide_passwords(text), text)


class ResolvedWordsTest(unittest.TestCase):
    def test_only_a_message_that_says_solved_and_nothing_else_counts(self) -> None:
        for text in ("حل شد", "حل شد.", "حل شد 👍", "سلام، مشکل حل شد. ممنون 🙏", "درست شده", "رفع\u200cشد", "حل شد حل شد", "Fixed!"):
            self.assertTrue(says_resolved(text), text)
        for text in (
            "حل شد؟",
            "حل نشد",
            "حل نشده",
            "حل شد ولی صفحه ورود هنوز خطا می‌دهد",
            "اگه حل شد خبر بدید",
            "ممنون",
            "انجام می‌شود",
            "",
        ):
            self.assertFalse(says_resolved(text), text)

    def test_emoji_count_only_alone(self) -> None:
        for text in ("👍", "👍🏽", "🙏 🙏", "👍🙏", "✅"):
            self.assertTrue(is_approving_emoji(text), text)
        for text in ("", " ", "👎", "👍👎", "باشه 👍", "❤️"):
            self.assertFalse(is_approving_emoji(text), text)


class MentionTest(unittest.TestCase):
    def test_invalid_handle_is_mentioned_by_id(self) -> None:
        thread = TicketThread(MagicMock(), MagicMock(), MagicMock(), MagicMock())
        self.assertEqual(thread.person(Person(telegram_id=5, telegram_username="Support205")), "@Support205")
        person = Person(telegram_id=5, telegram_username="A.B", display_name="a_bahrami")
        self.assertEqual(thread.person(person), '<a href="tg://user?id=5">a_bahrami</a>')


class SendTest(unittest.IsolatedAsyncioTestCase):
    async def test_message_is_repeated_only_when_nothing_was_sent(self) -> None:
        unopened = TimedOut()
        unopened.__cause__ = httpx.ConnectTimeout("x")
        maybe_sent = TimedOut()
        maybe_sent.__cause__ = httpx.ReadTimeout("x")
        for errors, delivered, calls in (([unopened, MagicMock()], True, 2), ([maybe_sent], False, 1)):
            bot = AsyncMock()
            bot.send_message.side_effect = errors
            with patch.object(telegram_messenger, "SEND_PAUSE_SECONDS", 0):
                sent = await TelegramMessenger(bot, AsyncMock()).send(1, "x")
            self.assertEqual(sent is not None, delivered)
            self.assertEqual(bot.send_message.await_count, calls)

    def test_slow_connections_get_time(self) -> None:
        request = build_application("2:b").bot.request
        self.assertEqual(request._client_kwargs["timeout"].connect, 20)
        self.assertIsInstance(request._client_kwargs["transport"], PacedTransport)

    async def test_long_message_leaves_in_small_pieces(self) -> None:
        received = []

        async def server(reader, writer):
            head = await reader.readuntil(b"\r\n\r\n")
            length = int(re.search(rb"content-length: (\d+)", head, re.IGNORECASE).group(1))
            pieces = []
            while sum(map(len, pieces)) < length:
                pieces.append(await reader.read(65536))
            received.append(pieces)
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()

        async with await asyncio.start_server(server, "127.0.0.1", 0) as listener:
            url = f"http://127.0.0.1:{listener.sockets[0].getsockname()[1]}/"
            async with httpx.AsyncClient(transport=PacedTransport()) as client:
                for body in ("کوتاه", "بلند" * 400):
                    await client.post(url, data={"text": body})
        short, long = received
        self.assertEqual(len(short), 1)
        self.assertGreater(len(long), 5)
        self.assertLessEqual(max(map(len, long)), 1000)
        self.assertEqual(parse_qs(b"".join(long).decode())["text"], ["بلند" * 400])

    async def test_reply_that_lost_its_post_is_logged(self) -> None:
        for root, alone in ((None, True), (MagicMock(), False)):
            bot = AsyncMock()
            bot.send_message.return_value = MagicMock(message_id=7, reply_to_message=root)
            with patch.object(telegram_messenger.LOGGER, "warning") as warning:
                self.assertTrue(await TelegramMessenger(bot, AsyncMock()).send(1, "x", reply_to=5))
            self.assertEqual(warning.called, alone)


class PrivateMessageTest(unittest.IsolatedAsyncioTestCase):
    async def test_main_bot_only_helps_when_the_ticket_bot_was_not_started(self) -> None:
        for error, main_bot_calls, delivered in (
            (None, 0, True),
            (BadRequest("Chat not found"), 1, True),
            (Forbidden("bot can't initiate conversation"), 1, True),
            (TimedOut(), 0, False),
        ):
            ticket_bot, main_bot = AsyncMock(), AsyncMock()
            ticket_bot.send_message.side_effect = error
            self.assertEqual(await TelegramMessenger(ticket_bot, main_bot).send_direct(5, "x"), delivered)
            self.assertEqual(main_bot.send_message.await_count, main_bot_calls)


class RoutingTest(unittest.TestCase):
    def test_shipped_configuration_is_valid(self) -> None:
        routing = load_routing(Path(DEFAULT_PATH) / "config" / "ticketing_channels.yaml")
        self.assertEqual(routing.labels_for(routing.channels[1]), ["telegram-issue", "social.parschat"])

    def test_channels_sharing_a_project_need_distinct_labels(self) -> None:
        for labels in ((None, "a"), ("a", "a")):
            channels = [
                {"name": str(n), "chat_id": n, "project_key": "P", "label": label} for n, label in enumerate(labels)
            ]
            with self.assertRaises(ValidationError):
                TicketRouting(channels=channels)

    def test_label_with_space_is_refused(self) -> None:
        with self.assertRaises(ValidationError):
            TicketRouting(channels=[{"name": "a", "chat_id": 1, "project_key": "P", "label": "telegram issue"}])


if __name__ == "__main__":
    unittest.main()
