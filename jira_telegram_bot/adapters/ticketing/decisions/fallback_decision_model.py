"""Tries the routes in order until one answers."""

from __future__ import annotations

from typing import Any
from typing import Dict
from typing import List
from typing import Sequence

from jira_telegram_bot import LOGGER
from jira_telegram_bot.adapters.ticketing.decisions.http_route import HttpDecisionRoute
from jira_telegram_bot.entities.ticketing import Decision
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface


class FallbackDecisionModel(DecisionModelInterface):
    """Any failure moves on: no credit, a blocked region, a timeout, a refusal."""

    def __init__(self, routes: Sequence[HttpDecisionRoute]) -> None:
        """Keep the routes.

        Args:
            routes: Routes with a key, most wanted first.
        """
        self.routes = list(routes)

    async def decide(self, state: Dict[str, Any], questions: Dict[str, DecisionQuestion]) -> Decision:
        """Answer every question; see the port."""
        failures: List[str] = []
        for route in self.routes:
            try:
                return await route.decide(state, questions)
            except DecisionError as error:
                LOGGER.warning(f"Decision route failed: {error}")
                failures.append(str(error))
        raise DecisionError("; ".join(failures) or "no decision route has a key")
