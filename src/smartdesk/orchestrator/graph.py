"""The LangGraph conversation graph (ADR-0006).

Two nodes: "classify" the latest message, then "respond" through the plain routing tables in
`routing.responders` and `drafting.flow`. Business rules live in plain modules; the graph only
sequences them. Two kinds of input skip the classifier: a UI action (an offer button or the
draft card, `action`), and a reply to SmartDesk's own pending question (the email it asked for,
or what the ticket should be about).
Session state is checkpointed per Session (thread) in memory (D-24). The latest
`TurnOutcome` is kept in state so the Application Service can log it and read the offer made on
that turn; before it is replaced, its request is passed to the next responder as
`TurnContext.previous_request`, so an accepted offer or a "that didn't work" can keep the
original request. Session state also holds the Employee's email, the active Ticket Draft and
any pending Ticket question (ticket 06).

Without an answer engine (offline development mode) the graph has a single reply node.
"""

import operator
from typing import Annotated, Any, NotRequired, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from smartdesk.answering.engine import AnswerEngine
from smartdesk.conversation import Turn
from smartdesk.drafting.flow import DraftingFlow, next_pending
from smartdesk.drafting.models import Action, PendingTicket, TicketDraft
from smartdesk.llm.provider import LLMProvider
from smartdesk.routing.intents import IntentResult, classify
from smartdesk.routing.responders import TurnContext, TurnOutcome, responders


class ConversationState(TypedDict):
    turns: Annotated[list[Turn], operator.add]
    classification: NotRequired[IntentResult]
    outcome: NotRequired[TurnOutcome]
    employee_email: NotRequired[str | None]
    draft: NotRequired[TicketDraft | None]
    pending: NotRequired[PendingTicket | None]
    action: NotRequired[Action | None]  # input only: cleared after every turn


Update = dict[str, Any]  # a node's partial state update

# Exactly the SmartDesk types stored in Session state. Registering them lets LangGraph restore
# them from checkpoints, and anything else is refused (safer than allowing arbitrary types).
CHECKPOINT_TYPES = [
    ("smartdesk.conversation", "Turn"),
    ("smartdesk.conversation", "Citation"),
    ("smartdesk.routing.intents", "IntentResult"),
    ("smartdesk.routing.responders", "TurnOutcome"),
    ("smartdesk.routing.responders", "EscalationOffer"),
    ("smartdesk.routing.responders", "UnresolvedRequest"),
    ("smartdesk.routing.responders", "SessionChanges"),
    ("smartdesk.drafting.models", "TicketDraft"),
    ("smartdesk.drafting.models", "PendingTicket"),
    ("smartdesk.drafting.models", "DraftChanges"),
    ("smartdesk.drafting.models", "Action"),
]

# The classification used when the classifier is skipped (UI actions, pending questions).
_NO_CLASSIFICATION = IntentResult(intent="ticket_request", search_query="", ticket_topic="none")


def new_checkpointer() -> InMemorySaver:
    return InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES))


def build_graph(
    llm: LLMProvider, checkpointer: InMemorySaver, answers: AnswerEngine | None = None
) -> CompiledStateGraph[Any]:
    builder = StateGraph(ConversationState)

    if answers is None:

        def offline_reply(state: ConversationState) -> Update:
            return {"turns": [Turn(role="assistant", content=llm.reply(state["turns"]))]}

        builder.add_node("reply", offline_reply)
        builder.add_edge(START, "reply")
        builder.add_edge("reply", END)
        return builder.compile(checkpointer=checkpointer)

    drafting = DraftingFlow(llm)
    routes = {**responders(llm, answers), **drafting.responders()}

    def context(state: ConversationState, classification: IntentResult) -> TurnContext:
        previous = state.get("outcome")
        return TurnContext(
            state["turns"],
            classification,
            previous_request=previous.request if previous else None,
            email=state.get("employee_email"),
            draft=state.get("draft"),
            pending=state.get("pending"),
            open_offer=previous.escalation_offer if previous else None,
        )

    def start(state: ConversationState) -> str:
        if state.get("action") is not None:
            return "respond"
        if drafting.answers_pending_question(context(state, _NO_CLASSIFICATION)):
            return "respond"
        return "classify"

    def classify_node(state: ConversationState) -> Update:
        pending = state.get("pending")
        classification = classify(
            llm,
            state["turns"],
            draft_pending=state.get("draft") is not None,
            ticket_question_pending=pending is not None and pending.step == "detail",
        )
        return {"classification": classification}

    def respond_node(state: ConversationState) -> Update:
        action = state.get("action")
        if action is not None:
            outcome = drafting.action(context(state, _NO_CLASSIFICATION), action)
        elif drafting.answers_pending_question(context(state, _NO_CLASSIFICATION)):
            outcome = drafting.continue_pending(context(state, _NO_CLASSIFICATION))
        else:
            classification = state.get("classification") or IntentResult(
                intent="unclear", search_query="", ticket_topic="none"
            )
            outcome = routes[classification.intent](context(state, classification))
        session = _session(outcome, state.get("pending"))
        return {"turns": [outcome.turn], "outcome": outcome, "action": None, **session}

    builder.add_node("classify", classify_node)
    builder.add_node("respond", respond_node)
    builder.add_conditional_edges(START, start, ["classify", "respond"])
    builder.add_edge("classify", "respond")
    builder.add_edge("respond", END)
    return builder.compile(checkpointer=checkpointer)


def _session(outcome: TurnOutcome, pending: PendingTicket | None) -> Update:
    """The Session state updates a turn asks for (ticket 06)."""
    changes = outcome.changes
    update: Update = {"pending": next_pending(pending, changes)}
    if changes is None:
        return update
    if changes.email is not None:
        update["employee_email"] = changes.email
    if changes.clear_draft:
        update["draft"] = None
    if changes.draft is not None:
        update["draft"] = changes.draft
    return update
