"""Application Service (spec module 1, D-23).

User interfaces call only these operations; they never touch the graph or business rules.
The service owns Session lifecycle and the authoritative conversation state.

Besides messages, the UI calls four actions (ticket 06): accepting or declining an Escalation
Offer, and editing or cancelling the Ticket Draft. Each is recorded in the conversation as the
Employee's reply, and draft actions name the draft ID and version the Employee was looking at,
so an action on an outdated draft is refused. `session_view` gives the UI what to render.
"""

import hashlib
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from smartdesk.answering.engine import AnswerEngine
from smartdesk.auth import Identity
from smartdesk.conversation import Citation, Turn
from smartdesk.conversation_store import ConversationStore
from smartdesk.drafting.gate import ConfirmationGate, CreationLedger, GateResult, InMemoryLedger
from smartdesk.drafting.models import (
    Action,
    DraftChanges,
    PendingTicket,
    TicketDraft,
    TicketResult,
)
from smartdesk.feedback import FeedbackStore
from smartdesk.llm.provider import LLMProvider
from smartdesk.observability import tracing
from smartdesk.observability.logging import log_event
from smartdesk.orchestrator import progress as stages
from smartdesk.orchestrator.graph import build_graph, new_checkpointer
from smartdesk.orchestrator.progress import report
from smartdesk.routing.responders import EscalationOffer, TurnOutcome, is_bare_confirmation
from smartdesk.status.flow import StatusView
from smartdesk.ticketing.models import Category, Priority, Ticketing

# Which ticketing the service uses, shown in the UI: never switched silently.
TicketingMode = Literal["jira", "mock", "none"]

# The UI's progress callback for the call being made (ticket 35). A context variable keeps one
# Employee's callback away from another's, because the service is shared between Sessions.
_PROGRESS: ContextVar[Callable[[str], None] | None] = ContextVar("smartdesk_progress", default=None)
_IDENTITY: ContextVar[Identity | None] = ContextVar("smartdesk_identity", default=None)


def _is_question(text: str, outcome: TurnOutcome | None) -> bool:
    return not is_bare_confirmation(text) and (
        outcome is None
        or outcome.intent not in {"draft_confirm", "draft_edit", "draft_cancel", "email_provided"}
    )


class Reply(BaseModel):
    """What the UI shows after an Employee message."""

    session_id: str
    text: str
    citations: tuple[Citation, ...] = ()


class SessionView(BaseModel):
    """Presentation-ready Session state for the UI (AC-J2)."""

    model_config = {"arbitrary_types_allowed": True}

    email: str | None = None
    draft: TicketDraft | None = None
    pending: PendingTicket | None = None
    offer_open: bool = False  # the latest turn ends with an Escalation Offer
    ticket_result: TicketResult | None = None  # the latest confirmed draft's outcome
    status_view: StatusView | None = None  # the Ticket list or details last shown
    status_current: bool = False  # it was read on the latest turn (AC-D7: never shown stale)


class ApplicationService:
    def __init__(
        self,
        llm: LLMProvider,
        answers: AnswerEngine | None = None,
        ticketing: Ticketing | None = None,
        *,
        ticketing_mode: TicketingMode | None = None,
        ledger: CreationLedger | None = None,
        recheck_wait_seconds: float = 2.0,
        agents: bool = False,
        require_auth: bool = False,
        feedback_path: Path = Path("var/feedback/feedback.sqlite3"),
        conversation_path: Path | None = None,
        trace_requests: bool = True,
    ) -> None:
        self._answers = answers
        self._llm = llm
        self._trace_requests = trace_requests
        self.requires_auth = require_auth
        self._owners: dict[str, str] = {}
        self._conversations = ConversationStore(conversation_path) if conversation_path else None
        self._resumed: set[str] = set()
        self._feedback_path = feedback_path
        self._feedback_store: FeedbackStore | None = None
        self.ticketing_mode: TicketingMode = _mode(ticketing, ticketing_mode)
        # The only path to Ticket creation: the confirmation gate (ADR-0002).
        self._ticketing = ticketing
        gate = (
            _ReportingGate(
                ticketing, ledger or InMemoryLedger(), recheck_wait_seconds=recheck_wait_seconds
            )
            if ticketing
            else None
        )
        self._gate = gate
        self._checkpointer = new_checkpointer()
        # agents: route Knowledge Base questions through the IT and HR agents (ticket 33).
        self.agents = agents
        self._graph = build_graph(llm, self._checkpointer, answers, gate, ticketing, agents=agents)

    def close(self) -> None:
        """Release resources such as the retrieval index lock."""
        if self._answers is not None:
            self._answers.close()
        close = getattr(self._ticketing, "close", None)
        if callable(close):
            close()

    def retrieval_evaluation(self, query: str):
        if self._answers is None:
            raise ValueError("A live retrieval index is required.")
        return self._answers.retrieval_evaluation(query)

    def prepare_evaluation(self) -> None:
        """Warm local retrieval models without making generation or embedding API calls."""
        if self._answers is not None:
            self._answers.prepare_evaluation()

    def evaluation_service(self) -> "ApplicationService":
        """Isolated mock-ticket workflow sharing the already-open, read-only answer engine.

        The caller must not close this clone: its answer engine belongs to the live service.
        No accounts, persistent conversations, or real ticket adapters are copied.
        """
        from smartdesk.ticketing.mock import InMemoryTicketing

        if self._answers is None:
            raise ValueError("A live knowledge-base answer engine is required for evaluation.")
        return ApplicationService(
            llm=self._llm,
            answers=self._answers,
            ticketing=InMemoryTicketing(),
            ticketing_mode="mock",
            agents=self.agents,
            trace_requests=False,
        )

    def start_session(self) -> str:
        session_id = uuid.uuid4().hex
        if self.requires_auth:
            identity = _IDENTITY.get()
            if identity is None:
                raise PermissionError("Sign in to continue.")
            self._owners[session_id] = identity.email
        log_event("session_started", session_id=session_id)
        return session_id

    @contextmanager
    def authenticated(self, identity: Identity) -> Iterator[None]:
        """Server-validated identity for this request; isolated across concurrent users."""
        token = _IDENTITY.set(identity)
        try:
            yield
        finally:
            _IDENTITY.reset(token)

    def _authorize(self, session_id: str) -> str | None:
        if not self.requires_auth:
            return None
        identity = _IDENTITY.get()
        if identity is None or self._owners.get(session_id) != identity.email:
            raise PermissionError("This conversation is not available to this account.")
        return identity.email

    def end_session(self, session_id: str) -> None:
        self._authorize(session_id)
        self._checkpointer.delete_thread(session_id)
        self._owners.pop(session_id, None)

    def saved_conversations(self) -> list[tuple[str, str, str]]:
        identity = _IDENTITY.get()
        if not self.requires_auth or identity is None:
            raise PermissionError("Sign in to view saved conversations.")
        if self._conversations is None:
            return []
        saved = []
        for session, _, updated in self._conversations.list_for(identity.email):
            state = self._checkpointer.serde.loads_typed(
                self._conversations.load(session, identity.email)
            )
            title = self._conversation_title(state)
            if title is not None:
                saved.append((session, title, updated))
        return saved

    @staticmethod
    def _conversation_title(state: dict[str, Any]) -> str | None:
        navigation = set(state.get("navigation_turns", []))
        turns = state.get("turns", [])
        latest = state.get("latest_question_index")
        if (
            isinstance(latest, int)
            and 0 <= latest < len(turns)
            and latest not in navigation
            and turns[latest].role == "employee"
        ):
            return turns[latest].content[:100]
        workflow_messages = {
            "confirm and create the ticket.",
            "cancel the ticket draft.",
            "check whether my ticket was created.",
        }
        return next(
            (
                turn.content[:100]
                for index, turn in reversed(list(enumerate(turns)))
                if turn.role == "employee"
                and index not in navigation
                and not is_bare_confirmation(turn.content)
                and turn.content.strip().lower() not in workflow_messages
            ),
            None,
        )

    def resume_conversation(self, session_id: str) -> None:
        identity = _IDENTITY.get()
        if not self.requires_auth or identity is None or self._conversations is None:
            raise PermissionError("Sign in to resume a saved conversation.")
        snapshot = self._conversations.load(session_id, identity.email)
        if session_id not in self._owners:
            state = self._checkpointer.serde.loads_typed(snapshot)
            state["action"] = None
            self._graph.update_state(self._config(session_id), state)
            self._owners[session_id] = identity.email
        self._resumed.add(session_id)

    def _save_conversation(self, session_id: str) -> None:
        if self._conversations is None or not self.requires_auth:
            return
        owner = self._authorize(session_id)
        state = dict(self._state(session_id))
        state["action"] = None
        title = self._conversation_title(state)
        if title is None:
            return
        kind, payload = self._checkpointer.serde.dumps_typed(state)
        self._conversations.save(session_id, str(owner), title[:100], kind, payload)

    def _feedback(self) -> FeedbackStore:
        if self._feedback_store is None:
            self._feedback_store = FeedbackStore(self._feedback_path)
        return self._feedback_store

    def _feedback_owner(self, session_id: str) -> str:
        return self._authorize(session_id) or self.session_view(session_id).email or "local-session"

    def _response_hash(self, session_id: str, turn: int) -> str:
        history = self.history(session_id)
        if turn < 0 or turn >= len(history) or history[turn].role != "assistant":
            raise ValueError("Select an assistant answer from this conversation.")
        return hashlib.sha256(history[turn].content.encode()).hexdigest()

    def answer_rating(self, session_id: str, turn: int) -> int | None:
        owner = self._feedback_owner(session_id)
        return self._feedback().rating(
            session_id, owner, turn, self._response_hash(session_id, turn)
        )

    def rate_answer(self, session_id: str, turn: int, rating: int) -> None:
        owner = self._feedback_owner(session_id)
        response_hash = self._response_hash(session_id, turn)
        self._feedback().rate(session_id, owner, turn, response_hash, rating)

    def conversation_feedback(self, session_id: str) -> str:
        owner = self._feedback_owner(session_id)
        return self._feedback().comment(session_id, owner)

    def save_conversation_feedback(self, session_id: str, comment: str) -> None:
        owner = self._feedback_owner(session_id)
        self._feedback().save_comment(session_id, owner, comment)

    def send_message(self, session_id: str, text: str) -> Reply:
        return self._run(session_id, text, None)

    def accept_offer(self, session_id: str) -> Reply:
        """The "Yes, create a ticket" button: starts the Ticket Draft, never creates a Ticket."""
        return self._run(session_id, "Yes, please create a ticket.", Action("accept_offer"))

    def decline_offer(self, session_id: str) -> Reply:
        return self._run(session_id, "No, thanks.", Action("decline_offer"))

    def edit_draft(
        self,
        session_id: str,
        draft_id: str,
        version: int,
        *,
        email: str | None = None,
        title: str | None = None,
        description: str | None = None,
        category: Category | None = None,
        priority: Priority | None = None,
    ) -> Reply:
        """Apply the draft card's edits to that exact draft version (a new version results)."""
        changes = DraftChanges(
            email=email, title=title, description=description, category=category, priority=priority
        )
        action = Action("edit_draft", draft_id, version, changes)
        return self._run(session_id, "I've edited the ticket draft.", action)

    def confirm_draft(self, session_id: str, draft_id: str, version: int) -> Reply:
        """The draft card's Confirm button: creates the Ticket for exactly this draft version,
        at most once, through the confirmation gate."""
        action = Action("confirm_draft", draft_id, version)
        return self._run(session_id, "Confirm and create the ticket.", action)

    def check_ticket(self, session_id: str) -> Reply:
        """The uncertain card's "Check again": look for the Ticket by its SmartDesk Reference.
        Never creates or resubmits anything."""
        return self._run(session_id, "Check whether my ticket was created.", Action("check_ticket"))

    def check_my_tickets(self, session_id: str) -> Reply:
        """The sidebar's "Check my tickets": the same as asking about them in the chat."""
        return self._run(session_id, "Check my tickets.", Action("check_my_tickets"))

    def view_ticket(self, session_id: str, key: str) -> Reply:
        """A status card's "View details". Only the Session email's own Tickets are shown."""
        action = Action("view_ticket", ticket_key=key)
        return self._run(session_id, f"Show me {key}.", action)

    def more_tickets(self, session_id: str) -> Reply:
        return self._run(session_id, "Show more tickets.", Action("more_tickets"))

    def cancel_draft(self, session_id: str, draft_id: str, version: int) -> Reply:
        action = Action("cancel_draft", draft_id, version)
        return self._run(session_id, "Cancel the ticket draft.", action)

    @contextmanager
    def reporting_progress(self, callback: Callable[[str], None]) -> Iterator[None]:
        """Report progress stages (`orchestrator.progress`) for the calls made inside this
        block, as each operation starts. Stages are fixed Employee-friendly wording."""
        token = _PROGRESS.set(callback)
        try:
            yield
        finally:
            _PROGRESS.reset(token)

    def reconcile_on_startup(self) -> int:
        """One lookup for each uncertain attempt left from earlier runs (ticket 08)."""
        return self._gate.reconcile_all() if self._gate else 0

    def session_view(self, session_id: str) -> SessionView:
        state = self._state(session_id)
        outcome: TurnOutcome | None = state.get("outcome")
        return SessionView(
            email=self._authorize(session_id) or state.get("employee_email"),
            draft=state.get("draft"),
            pending=state.get("pending"),
            offer_open=bool(outcome and outcome.escalation_offer),
            ticket_result=state.get("ticket_result"),
            status_view=state.get("status_view"),
            status_current=bool(
                outcome and outcome.intent == "status_check" and session_id not in self._resumed
            ),
        )

    def _run(self, session_id: str, text: str, action: Action | None) -> Reply:
        email = self._authorize(session_id)
        before = self._state(session_id)
        start = len(before.get("turns", []))
        inputs: dict[str, Any] = {"turns": [Turn(role="employee", content=text)], "action": action}
        if email:
            inputs.update(employee_email=email, authenticated_email=email)
        request_id = uuid.uuid4().hex
        started = time.perf_counter()
        with tracing.turn(thread_id=session_id, enabled=self._trace_requests) as trace:
            result = self._graph.invoke(
                inputs,
                config=self._config(session_id, _PROGRESS.get()),
            )
            last: Turn = result["turns"][-1]
            outcome: TurnOutcome | None = result.get("outcome")
            sensitive = set(result.get("sensitive_turns") or ())
            if start not in sensitive and not (
                outcome and outcome.intent in {"sensitive_disclosure", "safety_emergency"}
            ):
                trace.conversation(text, last.content)
            if outcome:
                trace.set(
                    intent=outcome.intent,
                    agent=outcome.agent,
                    answer_coverage=outcome.answer_coverage,
                    outcome=outcome.outcome,
                    escalation_offer=outcome.offer_reason,
                    ticket_action=outcome.ticket_action,
                )
        navigation = bool(
            action
            and action.kind in {"check_my_tickets", "view_ticket", "more_tickets"}
            and self.session_view(session_id).email
        )
        metadata: dict[str, Any] = {}
        if navigation:
            metadata["navigation_turns"] = [
                *before.get("navigation_turns", []),
                *range(start, len(result["turns"])),
            ]
        if action is None and _is_question(text, outcome):
            metadata.update(latest_question_index=start, latest_question_outcome=outcome)
        if metadata:
            self._graph.update_state(self._config(session_id), metadata)
        self._resumed.discard(session_id)
        if not navigation:
            self._save_conversation(session_id)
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
            ticket_action=outcome.ticket_action if outcome else None,
            agent=outcome.agent if outcome else None,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
        )
        return Reply(session_id=session_id, text=last.content, citations=last.citations)

    def history(self, session_id: str) -> list[Turn]:
        return list(self._state(session_id).get("turns", []))

    def hidden_navigation_turns(self, session_id: str) -> set[int]:
        return set(self._state(session_id).get("navigation_turns", []))

    def session_summary(
        self, session_id: str, hidden_navigation: set[int] | None = None
    ) -> dict[str, Any]:
        """Read-only session data and recorded routing metadata, never model reasoning."""
        state = self._state(session_id)
        turns = state.get("turns", [])
        outcome: TurnOutcome | None = state.get("outcome")
        hidden = set(state.get("sensitive_turns") or ())
        navigation = set(state.get("navigation_turns", [])) | (hidden_navigation or set())
        index = state.get("latest_question_index")
        if index is not None:
            outcome = state.get("latest_question_outcome")
        else:
            # Older in-memory conversations predate the summary metadata. Inspect recorded
            # checkpoints to recover the question AND its matching outcome, without model calls.
            for snapshot in self._graph.get_state_history(self._config(session_id)):
                previous = snapshot.values
                previous_turns = previous.get("turns", [])
                if not previous_turns or previous_turns[-1].role != "assistant":
                    continue
                candidates = [(i, t) for i, t in enumerate(previous_turns) if t.role == "employee"]
                if not candidates:
                    continue
                i, turn = candidates[-1]
                recorded = previous.get("outcome")
                if i not in navigation and _is_question(turn.content, recorded):
                    index, outcome = i, recorded
                    break
        latest = (index, turns[index]) if index is not None and index < len(turns) else None
        visible = [t for i, t in enumerate(turns) if i not in navigation]
        return {
            "email": self.session_view(session_id).email,
            "employee_messages": sum(t.role == "employee" for t in visible),
            "assistant_replies": sum(t.role == "assistant" for t in visible),
            "latest_request": (
                "Sensitive request (details hidden)"
                if latest and latest[0] in hidden
                else latest[1].content
                if latest
                else None
            ),
            "intent": outcome.intent if outcome else None,
            "agent": outcome.agent if outcome else None,
            "coverage": outcome.answer_coverage if outcome else None,
            "result": outcome.outcome if outcome else None,
            "ticket_action": outcome.ticket_action if outcome else None,
            "has_sources": bool(outcome and outcome.turn.citations),
            "support_offered": bool(outcome and outcome.escalation_offer),
        }

    def escalation_offer(self, session_id: str) -> EscalationOffer | None:
        """The offer to create a Ticket made on the Session's latest turn, if any.

        Accepting it only starts a Ticket Draft (ticket 06); nothing is created without the
        Employee confirming the current draft version (ticket 07).
        """
        outcome: TurnOutcome | None = self._state(session_id).get("outcome")
        return outcome.escalation_offer if outcome else None

    def new_conversation(self, session_id: str) -> str:
        """Start fresh, retaining previous conversations when persistence is configured."""
        self._authorize(session_id)
        if self._conversations is None:
            self.end_session(session_id)
        log_event("session_ended", session_id=session_id)
        return self.start_session()

    def _state(self, session_id: str) -> dict[str, Any]:
        self._authorize(session_id)
        return self._graph.get_state(self._config(session_id)).values

    @staticmethod
    def _config(session_id: str, progress: Callable[[str], None] | None = None) -> RunnableConfig:
        configurable: dict[str, Any] = {"thread_id": session_id}
        if progress is not None:
            configurable["progress"] = progress
        return {"configurable": configurable}


class _ReportingGate(ConfirmationGate):
    """The confirmation gate, also reporting "creating" and "checking" to the UI's progress
    callback at the moment it really does them (ticket 35). Its behaviour is unchanged."""

    def confirm(self, draft: TicketDraft) -> GateResult:
        report(_PROGRESS.get(), stages.CREATING)
        return super().confirm(draft)

    def reconcile(
        self, reference: str, *, lookups: int | None = None, wait_seconds: float | None = None
    ) -> GateResult:
        report(_PROGRESS.get(), stages.CHECKING)
        return super().reconcile(reference, lookups=lookups, wait_seconds=wait_seconds)


def _mode(ticketing: Ticketing | None, requested: TicketingMode | None) -> TicketingMode:
    """What the UI shows. With an adapter it's never "none"; the mock is always named."""
    if ticketing is None:
        return "none"
    if requested is not None and requested != "none":
        return requested
    from smartdesk.ticketing.mock import InMemoryTicketing

    return "mock" if isinstance(ticketing, InMemoryTicketing) else "jira"
