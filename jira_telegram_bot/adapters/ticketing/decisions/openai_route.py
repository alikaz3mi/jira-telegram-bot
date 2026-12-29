"""OpenAI's decisions endpoint, ``POST /v1/decisions``.

OpenAI does not serve Jev. ``gpt-6-luna`` answers the same typed questions and
is the only model the endpoint supports (developers.openai.com, December 2026).
"""

from __future__ import annotations

import json
from typing import Any
from typing import Dict

from jira_telegram_bot.adapters.ticketing.decisions.http_route import HttpDecisionRoute
from jira_telegram_bot.entities.ticketing import DecisionAnswer
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import QuestionKind


class OpenAIRoute(HttpDecisionRoute):
    """A yes/no question is a ``predicate``; questions and answers are lists."""

    path = "/decisions"

    def _request(self, state: Dict[str, Any], questions: Dict[str, DecisionQuestion]) -> Dict[str, Any]:
        """Build the request body."""
        return {
            "model": self.model,
            "input": json.dumps(state, ensure_ascii=False),
            "questions": [self._question(name, question) for name, question in questions.items()],
        }

    @staticmethod
    def _question(name: str, question: DecisionQuestion) -> Dict[str, Any]:
        """Convert one question."""
        if question.kind is QuestionKind.CHOICE:
            return {
                "type": "choice",
                "name": name,
                "instructions": question.instructions,
                "choices": [
                    {"value": value, "description": description} for value, description in question.options.items()
                ],
            }
        meaning = " ".join(f"Answer {value} when: {text}." for value, text in question.options.items())
        return {"type": "predicate", "name": name, "instructions": f"{question.instructions} {meaning}"}

    def _answers(self, data: Dict[str, Any]) -> Dict[str, DecisionAnswer]:
        """Read the answers."""
        answers = {}
        for answer in data["answers"]:
            if answer.get("type") == "predicate":
                answers[answer["name"]] = DecisionAnswer(confidence=answer["probability"])
            elif answer.get("type") == "choice":
                answers[answer["name"]] = DecisionAnswer(
                    choice=answer["choice"],
                    confidence=answer.get("confidence") or 0.0,
                )
        return answers
