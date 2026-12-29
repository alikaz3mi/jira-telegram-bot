"""Typed questions and answers exchanged with a decision model such as Jev."""

from __future__ import annotations

from enum import Enum
from typing import Any
from typing import Dict
from typing import Optional

from pydantic import BaseModel
from pydantic import Field


class QuestionKind(str, Enum):
    """Kinds of question the service asks."""

    YES_NO = "yes_no"
    CHOICE = "choice"


class DecisionQuestion(BaseModel):
    """One question. Options map an option id to its description."""

    kind: QuestionKind = Field(description="Yes/no or a choice from options")
    instructions: str = Field(description="The question")
    options: Dict[str, str] = Field(
        description="Choice: option id to description. Yes/no: what 'true' and 'false' mean",
    )


class DecisionAnswer(BaseModel):
    """Answer to one question."""

    choice: Optional[str] = Field(default=None, description="Chosen option of a choice question")
    confidence: float = Field(default=0.0, description="Confidence in the choice, or probability of yes")


class Decision(BaseModel):
    """All answers of one request."""

    route: str = Field(description="Route that answered")
    answers: Dict[str, DecisionAnswer] = Field(description="Question id to answer")
    usage: Dict[str, Any] = Field(default_factory=dict, description="Usage as reported by the route")
