"""Deterministic routing from a classified intent to its response (ADR-0006).

Plain code, outside LangGraph: the graph has one "respond" node that calls `respond`, so adding
an intent label means adding one entry here, not a new graph node.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from smartdesk.answering.engine import AnswerEngine
from smartdesk.answering.models import AnswerStatus, Outcome
from smartdesk.conversation import Turn
from smartdesk.llm.provider import LLMProvider
from smartdesk.routing.intents import CLARIFYING_QUESTION, Intent, IntentResult


@dataclass(frozen=True)
class TurnOutcome:
    """The assistant's turn plus privacy-safe metadata for logging (no conversation text)."""

    turn: Turn
    intent: Intent
    answer_coverage: AnswerStatus | None = None
    outcome: Outcome | None = None
    retrieved_chunk_ids: tuple[str, ...] = ()
    cited_chunk_ids: tuple[str, ...] = ()


Responder = Callable[[Sequence[Turn], IntentResult], TurnOutcome]


def responders(llm: LLMProvider, answers: AnswerEngine) -> dict[Intent, Responder]:
    def knowledge_base(conversation: Sequence[Turn], result: IntentResult) -> TurnOutcome:
        answer = answers.answer(conversation, result.search_query)
        turn = Turn(role="assistant", content=answer.text, citations=answer.citations)
        return TurnOutcome(
            turn,
            result.intent,
            answer.coverage,
            answer.outcome,
            answer.retrieved_chunk_ids,
            answer.cited_chunk_ids,
        )

    def small_talk(conversation: Sequence[Turn], result: IntentResult) -> TurnOutcome:
        return TurnOutcome(Turn(role="assistant", content=llm.reply(conversation)), result.intent)

    def unclear(conversation: Sequence[Turn], result: IntentResult) -> TurnOutcome:
        return TurnOutcome(Turn(role="assistant", content=CLARIFYING_QUESTION), result.intent)

    return {
        "knowledge_base_question": knowledge_base,
        "small_talk": small_talk,
        "unclear": unclear,
    }
