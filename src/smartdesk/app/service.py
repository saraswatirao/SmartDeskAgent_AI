"""Application Service (spec module 1, D-23).

User interfaces call only these operations; they never touch the graph or business rules.
The service owns Session lifecycle and the authoritative conversation state.
"""

import time
import uuid
from typing import Any

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from smartdesk.answering.engine import AnswerEngine
from smartdesk.conversation import Citation, Turn
from smartdesk.llm.provider import LLMProvider
from smartdesk.observability.logging import log_event
from smartdesk.orchestrator.graph import build_graph, new_checkpointer
from smartdesk.routing.responders import EscalationOffer, TurnOutcome


class Reply(BaseModel):
    """What the UI shows after an Employee message."""

    session_id: str
    text: str
    citations: tuple[Citation, ...] = ()


class ApplicationService:
    def __init__(self, llm: LLMProvider, answers: AnswerEngine | None = None) -> None:
        self._answers = answers
        self._checkpointer = new_checkpointer()
        self._graph = build_graph(llm, self._checkpointer, answers)

    def close(self) -> None:
        """Release resources such as the retrieval index lock."""
        if self._answers is not None:
            self._answers.close()

    def start_session(self) -> str:
        session_id = uuid.uuid4().hex
        log_event("session_started", session_id=session_id)
        return session_id

    def send_message(self, session_id: str, text: str) -> Reply:
        request_id = uuid.uuid4().hex
        started = time.perf_counter()
        result = self._graph.invoke(
            {"turns": [Turn(role="employee", content=text)]},
            config=self._config(session_id),
        )
        last: Turn = result["turns"][-1]
        outcome: TurnOutcome | None = result.get("outcome")
        log_event(
            "turn_completed",
            session_id=session_id,
            request_id=request_id,
            intent=outcome.intent if outcome else "offline",
            answer_coverage=outcome.answer_coverage if outcome else None,
            outcome=outcome.outcome if outcome else None,
            passage_ids=list(outcome.retrieved_chunk_ids) if outcome else [],
            cited_passage_ids=list(outcome.cited_chunk_ids) if outcome else [],
            escalation_offer=outcome.offer_reason if outcome else None,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
        )
        return Reply(session_id=session_id, text=last.content, citations=last.citations)

    def history(self, session_id: str) -> list[Turn]:
        return list(self._state(session_id).get("turns", []))

    def escalation_offer(self, session_id: str) -> EscalationOffer | None:
        """The offer to create a Ticket made on the Session's latest turn, if any.

        Accepting it only starts a Ticket Draft (ticket 06); nothing is created without the
        Employee confirming the current draft version (ticket 07).
        """
        outcome: TurnOutcome | None = self._state(session_id).get("outcome")
        return outcome.escalation_offer if outcome else None

    def new_conversation(self, session_id: str) -> str:
        """Invalidate the Session and delete its checkpoints, then start a fresh one (D-24)."""
        self._checkpointer.delete_thread(session_id)
        log_event("session_ended", session_id=session_id)
        return self.start_session()

    def _state(self, session_id: str) -> dict[str, Any]:
        return self._graph.get_state(self._config(session_id)).values

    @staticmethod
    def _config(session_id: str) -> RunnableConfig:
        return {"configurable": {"thread_id": session_id}}
