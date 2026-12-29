"""What every decision route shares: one HTTP call and one failure type."""

from __future__ import annotations

from abc import abstractmethod
from typing import Any
from typing import Dict

import httpx

from jira_telegram_bot.entities.ticketing import Decision
from jira_telegram_bot.entities.ticketing import DecisionAnswer
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import QuestionKind
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface


class HttpDecisionRoute(DecisionModelInterface):
    """Posts one request and checks that every question was answered."""

    path: str

    def __init__(self, name: str, model: str, client: httpx.AsyncClient) -> None:
        """Keep the connection.

        Args:
            name: Route name for logs.
            model: Model id as this provider spells it.
            client: Client with base URL, key and timeout set.
        """
        self.name = name
        self.model = model
        self.client = client

    async def decide(self, state: Dict[str, Any], questions: Dict[str, DecisionQuestion]) -> Decision:
        """Answer every question; see the port."""
        try:
            response = await self.client.post(self.path, json=self._request(state, questions))
        except httpx.HTTPError as error:
            raise DecisionError(f"{self.name} unreachable: {type(error).__name__}") from error
        if response.status_code != 200:
            raise DecisionError(f"{self.name} answered {response.status_code}: {response.text[:200]}")
        try:
            data = response.json()
            answers = self._answers(data)
            missing = [
                name
                for name, question in questions.items()
                if name not in answers
                or (question.kind is QuestionKind.CHOICE and answers[name].choice not in question.options)
            ]
            usage = data.get("usage") or {}
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise DecisionError(f"{self.name} sent an unreadable answer: {error!r}") from error
        if missing:
            raise DecisionError(f"{self.name} left questions unanswered: {', '.join(missing)}")
        return Decision(route=self.name, answers=answers, usage=usage)

    @abstractmethod
    def _request(self, state: Dict[str, Any], questions: Dict[str, DecisionQuestion]) -> Dict[str, Any]:
        """Build the request body."""

    @abstractmethod
    def _answers(self, data: Dict[str, Any]) -> Dict[str, DecisionAnswer]:
        """Read the answers; a refused question is left out."""
