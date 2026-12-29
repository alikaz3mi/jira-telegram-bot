"""Wire formats and configuration rules."""

from __future__ import annotations

import json
import unittest
from datetime import datetime
from datetime import timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
from jira import JIRAError
from pydantic import ValidationError

from jira_telegram_bot import DEFAULT_PATH
from jira_telegram_bot.adapters.ticketing.channel_file import load_routing
from jira_telegram_bot.adapters.ticketing.decisions.fallback_decision_model import FallbackDecisionModel
from jira_telegram_bot.adapters.ticketing.decisions.jev_route import JevRoute
from jira_telegram_bot.adapters.ticketing.decisions.openai_route import OpenAIRoute
from jira_telegram_bot.adapters.ticketing.jira_issue_tracker import JiraIssueTracker
from jira_telegram_bot.adapters.ticketing.jira_issue_tracker import ROOT_CAUSE
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import IssueDraft
from jira_telegram_bot.entities.ticketing import Person
from jira_telegram_bot.entities.ticketing import QuestionKind
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.frameworks.ticketing.container import build_routes
from jira_telegram_bot.settings.ticketing_settings import TicketingSettings
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueRejected
from jira_telegram_bot.use_cases.interfaces.ticketing import TransitionUnavailable
from jira_telegram_bot.use_cases.ticketing.post_text import hide_passwords
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread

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
        with self.assertRaises(JIRAError):
            await self.tracker.create(draft)


class HidePasswordsTest(unittest.TestCase):
    def test_passwords_are_replaced(self) -> None:
        for text, secret in (
            ("a@b.com\nabcdefgh", "abcdefgh"),
            ("a@b.com\nP@ss.w0rd!", "P@ss.w0rd!"),
            ("رمز: abcd", "abcd"),
            ("رمز عبور ab12", "ab12"),
            ("password=hunter", "hunter"),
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
            "#ID4719",
            "3f2c1a44-9b7e-4c1d-8a55-0123456789ab",
            "صفحه رمز عبور باز نمی‌شود",
            "password reset page is broken",
            "خطای 503 در پنل",
        ):
            self.assertEqual(hide_passwords(text), text)


class MentionTest(unittest.TestCase):
    def test_invalid_handle_is_mentioned_by_id(self) -> None:
        thread = TicketThread(MagicMock(), MagicMock(), MagicMock())
        self.assertEqual(thread.person(Person(telegram_id=5, telegram_username="Support205")), "@Support205")
        person = Person(telegram_id=5, telegram_username="A.B", display_name="a_bahrami")
        self.assertEqual(thread.person(person), '<a href="tg://user?id=5">a_bahrami</a>')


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
