"""Application Service (spec module 1, D-23).

User interfaces call only these operations; they never touch the graph or business rules.
The service owns Session lifecycle and the authoritative conversation state.

Besides messages, the UI calls four actions (ticket 06): accepting or declining an Escalation
Offer, and editing or cancelling the Ticket Draft. Each is recorded in the conversation as the
Employee's reply, and draft actions name the draft ID and version the Employee was looking at,
so an action on an outdated draft is refused. `session_view` gives the UI what to render.
"""

import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from smartdesk.answering.engine import AnswerEngine
from smartdesk.conversation import Citation, Turn
from smartdesk.drafting.gate import ConfirmationGate, CreationLedger, GateResult, InMemoryLedger
from smartdesk.drafting.models import (
    Action,
    DraftChanges,
    PendingTicket,
    TicketDraft,
    TicketResult,
)
from smartdesk.llm.provider import LLMProvider
from smartdesk.observability.logging import log_event
from smartdesk.orchestrator import progress as stages
from smartdesk.orchestrator.graph import build_graph, new_checkpointer
from smartdesk.orchestrator.progress import report
from smartdesk.routing.responders import EscalationOffer, TurnOutcome
from smartdesk.status.flow import StatusView
from smartdesk.ticketing.models import Category, Priority, Ticketing

# Which ticketing the service uses, shown in the UI: never switched silently.
TicketingMode = Literal["jira", "mock", "none"]

# The UI's progress callback for the call being made (ticket 35). A context variable keeps one
# Employee's callback away from another's, because the service is shared between Sessions.
_PROGRESS: ContextVar[Callable[[str], None] | None] = ContextVar("smartdesk_progress", default=None)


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
    ) -> None:
        self._answers = answers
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

    def start_session(self) -> str:
        session_id = uuid.uuid4().hex
        log_event("session_started", session_id=session_id)
        return session_id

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
            email=state.get("employee_email"),
            draft=state.get("draft"),
            pending=state.get("pending"),
            offer_open=bool(outcome and outcome.escalation_offer),
            ticket_result=state.get("ticket_result"),
            status_view=state.get("status_view"),
            status_current=bool(outcome and outcome.intent == "status_check"),
        )

    def _run(self, session_id: str, text: str, action: Action | None) -> Reply:
        request_id = uuid.uuid4().hex
        started = time.perf_counter()
        result = self._graph.invoke(
            {"turns": [Turn(role="employee", content=text)], "action": action},
            config=self._config(session_id, _PROGRESS.get()),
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
            ticket_action=outcome.ticket_action if outcome else None,
            agent=outcome.agent if outcome else None,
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
