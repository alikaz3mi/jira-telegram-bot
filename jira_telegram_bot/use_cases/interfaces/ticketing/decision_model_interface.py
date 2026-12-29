"""Port to a decision model."""

from __future__ import annotations

from abc import ABC
from abc import abstractmethod
from typing import Any
from typing import Dict

from jira_telegram_bot.entities.ticketing import Decision
from jira_telegram_bot.entities.ticketing import DecisionQuestion


class DecisionError(Exception):
    """No usable answer came back."""


class DecisionModelInterface(ABC):
    """Answers typed questions about a state."""

    @abstractmethod
    async def decide(self, state: Dict[str, Any], questions: Dict[str, DecisionQuestion]) -> Decision:
        """Answer every question.

        Args:
            state: Evidence shared by all questions.
            questions: Question id to question.

        Returns:
            One answer per question.

        Raises:
            DecisionError: If any question stays unanswered.
        """
