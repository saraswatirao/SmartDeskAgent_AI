"""Application Service (spec module 1, D-23).

User interfaces call only these operations; they never touch the graph or business rules.
The service owns Session lifecycle and the authoritative conversation state.
"""

import time
import uuid

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from smartdesk.llm.provider import LLMProvider, Turn
from smartdesk.observability.logging import log_event
from smartdesk.orchestrator.graph import build_graph
from smartdesk.retrieval.index import Retriever


class Reply(BaseModel):
    """What the UI shows after an Employee message."""

    session_id: str
    text: str


class ApplicationService:
    def __init__(self, llm: LLMProvider, retriever: Retriever | None = None) -> None:
        # The retriever is opened (and validated) at startup; answers start using it in ticket 15.
        self.retriever = retriever
        self._checkpointer = InMemorySaver()
        self._graph = build_graph(llm, self._checkpointer)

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
        reply_text = result["turns"][-1].content
        log_event(
            "turn_completed",
            session_id=session_id,
            request_id=request_id,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
        )
        return Reply(session_id=session_id, text=reply_text)

    def history(self, session_id: str) -> list[Turn]:
        snapshot = self._graph.get_state(self._config(session_id))
        return list(snapshot.values.get("turns", []))

    def new_conversation(self, session_id: str) -> str:
        """Invalidate the Session and delete its checkpoints, then start a fresh one (D-24)."""
        self._checkpointer.delete_thread(session_id)
        log_event("session_ended", session_id=session_id)
        return self.start_session()

    @staticmethod
    def _config(session_id: str) -> RunnableConfig:
        return {"configurable": {"thread_id": session_id}}
