"""Turns a channel post into the summary and type of an issue."""

from __future__ import annotations

from typing import Dict

from pydantic import BaseModel
from pydantic import Field

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import DecisionQuestion
from jira_telegram_bot.entities.ticketing import QuestionKind
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface
from jira_telegram_bot.use_cases.ticketing.post_text import hashtags
from jira_telegram_bot.use_cases.ticketing.post_text import hide_private_data
from jira_telegram_bot.use_cases.ticketing.post_text import shorten
from jira_telegram_bot.use_cases.ticketing.post_text import title_lines

BUG = "Bug"
TASK = "Task"
_TYPE = "issue_type"
_TITLE = "title_line"

TYPE_QUESTION = DecisionQuestion(
    kind=QuestionKind.CHOICE,
    instructions=(
        "A support agent posted this message, usually in Persian, about a software product. "
        "Is it a report that something is broken, or a request for work?"
    ),
    options={
        BUG: "Something that should work is broken, slow, wrong or shows an error",
        TASK: "A request, question, price estimate, change or new feature; also when it is unclear",
    },
)


class PostDescription(BaseModel):
    """What the issue will be called and which type it gets."""

    summary: str = Field(description="One line in the language of the post")
    issue_type: str = Field(description="Bug or Task")


class DescribePostUseCase:
    """The model only chooses: it cannot write, so it cannot invent."""

    def __init__(self, decisions: DecisionModelInterface) -> None:
        """Keep the decision model.

        Args:
            decisions: Jev, behind its routes.
        """
        self._decisions = decisions

    async def execute(self, text: str) -> PostDescription:
        """Describe a post.

        A ``#bug`` hashtag settles the type. If the model is unreachable the
        post still becomes a Task named after its first line.

        Args:
            text: Post text or caption.

        Returns:
            Summary and type.
        """
        lines = title_lines(text)
        tagged_bug = any(tag.lower() == "#bug" for tag in hashtags(text))
        questions: Dict[str, DecisionQuestion] = {}
        if not tagged_bug and lines:
            questions[_TYPE] = TYPE_QUESTION
        if len(lines) > 1:
            questions[_TITLE] = DecisionQuestion(
                kind=QuestionKind.CHOICE,
                instructions="Which line, on its own, best tells a developer what the message is about?",
                options={str(number): line for number, line in enumerate(lines, start=1)},
            )
        chosen: Dict[str, str] = {}
        if questions:
            try:
                decision = await self._decisions.decide({"message": hide_private_data(text)}, questions)
                chosen = {name: answer.choice or "" for name, answer in decision.answers.items()}
            except DecisionError as error:
                LOGGER.warning(f"Post described without a model: {error}")
        title = questions[_TITLE].options.get(chosen.get(_TITLE, "")) if _TITLE in questions else None
        summary = title or (lines[0] if lines else " ".join(hashtags(text)) or fa.TICKET_NO_TEXT)
        return PostDescription(
            summary=shorten(summary),
            issue_type=BUG if tagged_bug or chosen.get(_TYPE) == BUG else TASK,
        )
