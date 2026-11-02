"""Answer data types (D-08, D-09, ADR-0003).

`StructuredAnswer` is the schema the model must return. Everything else is computed by code.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from smartdesk.conversation import Citation

AnswerStatus = Literal["answered", "partially_answered", "unanswered"]
Outcome = Literal[
    "answered", "clarification", "no_evidence", "invalid_citation", "model_unanswered"
]


class AnswerComponent(BaseModel):
    """One part of the Employee's question and what the passages say about it."""

    question_part: str
    status: AnswerStatus
    answer: str
    passage_labels: list[str]  # labels of the passages relied on, such as "P1"


class StructuredAnswer(BaseModel):
    components: list[AnswerComponent]
    # Set when the passages cover several different subjects and the question doesn't say which
    # one is meant; one label per distinct option. Code builds the clarifying question from them.
    needs_clarification: bool
    clarification_labels: list[str]


@dataclass(frozen=True)
class GroundedAnswer:
    """What the answer engine returns to the conversation flow."""

    text: str
    coverage: AnswerStatus | None  # Answer Coverage, computed by code; None for a clarification
    outcome: Outcome
    citations: tuple[Citation, ...]
    retrieved_chunk_ids: tuple[str, ...]
    cited_chunk_ids: tuple[str, ...]
    # The Employee's own words naming parts that aren't fully answered (verified by code).
    unresolved_parts: tuple[str, ...] = ()
