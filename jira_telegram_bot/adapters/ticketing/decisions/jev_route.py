"""Jev in its native format, ``POST /systemone``, as GapGPT and OpenRouter serve it.

Reference: docs.typesafe.ai/api.md and OpenRouter's "Submit a System One request".
"""

from __future__ import annotations

from typing import Any
from typing import Dict

from jira_telegram_bot.adapters.ticketing.decisions.http_route import HttpDecisionRoute
from jira_telegram_bot.entities.ticketing import DecisionAnswer
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import QuestionKind


class JevRoute(HttpDecisionRoute):
    """A yes/no question is a ``noul``, answered with the probability of yes."""

    path = "/systemone"

    def _request(self, state: Dict[str, Any], questions: Dict[str, DecisionQuestion]) -> Dict[str, Any]:
        """Build the request body."""
        kinds = {QuestionKind.YES_NO: "noul", QuestionKind.CHOICE: "choice"}
        return {
            "model": self.model,
            "state": state,
            "questions": {
                name: {
                    "type": kinds[question.kind],
                    "instructions": question.instructions,
                    "criteria": question.options,
                }
                for name, question in questions.items()
            },
        }

    def _answers(self, data: Dict[str, Any]) -> Dict[str, DecisionAnswer]:
        """Read the answers."""
        answers = {}
        for name, answer in data["answers"].items():
            if answer.get("type") == "noul":
                answers[name] = DecisionAnswer(confidence=answer["noul"])
            elif answer.get("type") == "choice":
                answers[name] = DecisionAnswer(choice=answer["choice"], confidence=answer.get("confidence") or 0.0)
        return answers
