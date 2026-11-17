"""The LangGraph conversation graph (ADR-0006, tickets 18 and 33).

"classify" labels the latest message; conditional edges then route it, in this order:
1. "safety": a Safety Emergency, found by the deterministic pre-screen before any model call
   or by the classifier, gets the fixed safety response (AC-E3);
2. "confidential": a Sensitive Disclosure, or a ticket asked for right after one, gets the
   HR Agent's confidential route, never a Ticket (AC-E1);
3. "screen": a message that might be sensitive (the classifier's hint or sensitive words) is
   screened by the HR Agent first; if it isn't a disclosure it continues as usual (AC-E2);
4. "agents" (when enabled): a Knowledge Base question goes to the IT Agent, the HR Agent or
   both (mixed), by domain, and an IT problem report to the IT Agent's triage (ticket 33);
5. "respond": everything else, through the plain routing tables in `routing.responders`,
   `drafting.flow` and `status.flow`, unchanged.
Business rules live in plain modules and the agents; the graph only sequences them. Two kinds
of input skip the classifier: a UI action (an offer button or the draft card, `action`), and a
reply to SmartDesk's own email question that is just the email (`only_an_email`). A reply
with anything more is classified and screened like any other message, then still completes
the pending question unless it was routed elsewhere (AC-E4). Ticket creation is reached
only through the draft flow and its confirmation gate, never from an agent directly.
Sensitive Disclosure messages are listed in `sensitive_turns` and withheld from the
conversation every node sees afterwards (AC-E4). `active_domain` keeps a follow-up with the
agent that answered the previous question.
Session state is checkpointed per Session (thread) in memory (D-24). The latest
`TurnOutcome` is kept in state so the Application Service can log it and read the offer made on
that turn; before it is replaced, its request is passed to the next responder as
`TurnContext.previous_request`, so an accepted offer or a "that didn't work" can keep the
original request. Session state also holds the Employee's email, the active Ticket Draft and
any pending Ticket question (ticket 06).

Without an answer engine (offline development mode) the graph has a single reply node.
"""

import operator
from collections.abc import Callable
from typing import Annotated, Any, NotRequired, TypedDict, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from smartdesk.agents.hr_agent import CONFIDENTIAL_NO_TICKET, SENSITIVE_KINDS, HRAgent
from smartdesk.agents.it_agent import ITAgent
from smartdesk.agents.mixed import answer_mixed
from smartdesk.agents.safety import (
    has_sensitive_terms,
    is_safety_emergency,
    safety_outcome,
    withhold,
)
from smartdesk.answering.engine import AnswerEngine
from smartdesk.conversation import Turn
from smartdesk.drafting.emails import only_an_email
from smartdesk.drafting.flow import DraftingFlow, next_pending
from smartdesk.drafting.gate import ConfirmationGate
from smartdesk.drafting.models import Action, PendingTicket, TicketDraft, TicketResult
from smartdesk.llm.provider import LLMProvider
from smartdesk.orchestrator.progress import (
    DRAFTING,
    LOOKING_UP,
    UNDERSTANDING,
    report,
    stage_for_action,
    stage_for_intent,
)
from smartdesk.routing.intents import IntentResult, classify
from smartdesk.routing.responders import TurnContext, TurnOutcome, responders
from smartdesk.status.flow import StatusFlow, StatusView
from smartdesk.ticketing.models import Ticketing


class ConversationState(TypedDict):
    turns: Annotated[list[Turn], operator.add]
    navigation_turns: NotRequired[list[int]]
    latest_question_index: NotRequired[int]
    latest_question_outcome: NotRequired[TurnOutcome | None]
    classification: NotRequired[IntentResult]
    outcome: NotRequired[TurnOutcome]
    employee_email: NotRequired[str | None]
    authenticated_email: NotRequired[str | None]
    draft: NotRequired[TicketDraft | None]
    pending: NotRequired[PendingTicket | None]
    ticket_result: NotRequired[TicketResult | None]  # the latest confirmed draft's outcome
    status_view: NotRequired[StatusView | None]  # the Ticket list or details last shown
    action: NotRequired[Action | None]  # input only: cleared after every turn
    sensitive_turns: Annotated[list[int], operator.add]  # withheld messages (ticket 18)
    active_domain: NotRequired[str | None]  # "it" or "hr": the agent of the last answer


Update = dict[str, Any]  # a node's partial state update

# Exactly the SmartDesk types stored in Session state. Registering them lets LangGraph restore
# them from checkpoints, and anything else is refused (safer than allowing arbitrary types).
CHECKPOINT_TYPES = [
    ("smartdesk.conversation", "Turn"),
    ("smartdesk.conversation", "Citation"),
    ("smartdesk.routing.intents", "IntentResult"),
    ("smartdesk.routing.intents", "SubQuestion"),
    ("smartdesk.routing.responders", "TurnOutcome"),
    ("smartdesk.routing.responders", "EscalationOffer"),
    ("smartdesk.routing.responders", "UnresolvedRequest"),
    ("smartdesk.routing.responders", "SessionChanges"),
    ("smartdesk.drafting.models", "TicketDraft"),
    ("smartdesk.drafting.models", "PendingTicket"),
    ("smartdesk.drafting.models", "DraftChanges"),
    ("smartdesk.drafting.models", "Action"),
    ("smartdesk.drafting.models", "TicketResult"),
    ("smartdesk.status.flow", "StatusView"),
    ("smartdesk.ticketing.models", "TicketSummary"),
    ("smartdesk.ticketing.models", "TicketDetails"),
    ("smartdesk.ticketing.models", "EmployeeUpdate"),
]

# The classification used when the classifier is skipped (UI actions, pending questions).
_NO_CLASSIFICATION = IntentResult(
    intent="ticket_request",
    search_query="",
    ticket_topic="none",
    domain="none",
    sub_questions=[],
    sensitive=False,
)


_UNCLEAR = _NO_CLASSIFICATION.model_copy(update={"intent": "unclear"})


def new_checkpointer() -> InMemorySaver:
    return InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES))


def build_graph(
    llm: LLMProvider,
    checkpointer: InMemorySaver,
    answers: AnswerEngine | None = None,
    gate: ConfirmationGate | None = None,
    ticketing: Ticketing | None = None,
    *,
    agents: bool = False,
) -> CompiledStateGraph[Any]:
    builder = StateGraph(ConversationState)

    if answers is None:

        def offline_reply(state: ConversationState) -> Update:
            return {"turns": [Turn(role="assistant", content=llm.reply(state["turns"]))]}

        builder.add_node("reply", offline_reply)
        builder.add_edge(START, "reply")
        builder.add_edge("reply", END)
        return builder.compile(checkpointer=checkpointer)

    drafting = DraftingFlow(llm, gate)
    status = StatusFlow(ticketing, ticketing.project_key if ticketing else "SD")
    routes = {**responders(llm, answers), **drafting.responders(), **status.responders()}
    it_agent = ITAgent(llm, answers, drafting)
    hr_agent = HRAgent(llm, answers)

    def visible(state: ConversationState) -> list[Turn]:
        """The conversation with Sensitive Disclosures withheld (ticket 18, AC-E4)."""
        return withhold(state["turns"], set(state.get("sensitive_turns") or ()))

    def context(state: ConversationState, classification: IntentResult) -> TurnContext:
        previous = state.get("outcome")
        return TurnContext(
            visible(state),
            classification,
            previous_request=previous.request if previous else None,
            email=state.get("employee_email"),
            authenticated_email=state.get("authenticated_email"),
            draft=state.get("draft"),
            pending=state.get("pending"),
            open_offer=previous.escalation_offer if previous else None,
            shown_draft=previous.shown_draft if previous else None,
            ticket_result=state.get("ticket_result"),
            status_view=state.get("status_view"),
        )

    def start(state: ConversationState) -> str:
        if state.get("action") is not None:
            return "respond"
        message = state["turns"][-1].content
        if is_safety_emergency(message):
            return "safety"  # before any model call: works even if the model is down
        if answers_pending(state) and only_an_email(message):
            return "respond"  # just the email: nothing else to classify or screen
        return "classify"

    def answers_pending(state: ConversationState) -> bool:
        unclassified = context(state, _NO_CLASSIFICATION)
        return drafting.answers_pending_question(unclassified) or status.answers_pending_question(
            unclassified
        )

    def classify_node(state: ConversationState, config: RunnableConfig) -> Update:
        report(_progress(config), UNDERSTANDING)
        pending = state.get("pending")
        classification = classify(
            llm,
            visible(state),
            draft_pending=state.get("draft") is not None,
            ticket_question_pending=pending is not None and pending.step in ("detail", "category"),
        )
        return {"classification": classification}

    def respond_node(state: ConversationState, config: RunnableConfig) -> Update:
        action = state.get("action")
        unclassified = context(state, _NO_CLASSIFICATION)
        progress = _progress(config)
        if action is not None:
            report(progress, _drafting_only_if_written(stage_for_action(action), state))
        elif drafting.answers_pending_question(unclassified):
            report(progress, DRAFTING)  # the reply carries the email: the draft is written now
        elif status.answers_pending_question(unclassified):
            report(progress, LOOKING_UP)
        elif (classified := state.get("classification")) is not None:
            stage = stage_for_intent(classified.intent)
            report(progress, _drafting_only_if_written(stage, state))
        if action is not None and action.kind == "check_my_tickets":
            outcome = status.check_my_tickets(unclassified)
        elif action is not None and action.kind == "view_ticket":
            outcome = status.view_ticket(unclassified, action.ticket_key)
        elif action is not None and action.kind == "more_tickets":
            outcome = status.more_tickets(unclassified)
        elif action is not None:
            outcome = drafting.action(unclassified, action)
        elif drafting.answers_pending_question(unclassified):
            outcome = drafting.continue_pending(unclassified)
        elif status.answers_pending_question(unclassified):
            outcome = status.continue_pending(unclassified)
        elif drafting.wants_check_again(unclassified, state.get("classification")):
            outcome = drafting.action(unclassified, Action("check_ticket"))
        else:
            classification = _classified(state)
            outcome = routes[classification.intent](context(state, classification))
        return _finish(state, outcome)

    def route(state: ConversationState) -> str:
        """Where a classified message goes (see the module docstring for the order)."""
        classification = _classified(state)
        previous = state.get("outcome")
        message = state["turns"][-1].content
        if classification.intent == "safety_emergency":
            return "safety"
        if _asks_ticket_after_confidential(classification, previous):
            return "confidential"
        if (
            classification.intent == "sensitive_disclosure"
            or classification.sensitive
            or has_sensitive_terms(message)
        ):
            return "screen"
        if answers_pending(state):
            return "respond"  # the email SmartDesk asked for, with a few more words
        return "agents" if for_agents(state) else "respond"

    def for_agents(state: ConversationState) -> bool:
        """A Knowledge Base question with a known domain, or a new IT problem report."""
        if not agents:
            return False
        classification = _classified(state)
        if classification.intent == "knowledge_base_question":
            return _domain(state) in ("it", "hr", "mixed")
        return (
            classification.intent == "ticket_request"
            and classification.ticket_topic == "new_problem"
            and _domain(state) == "it"
            and state.get("draft") is None
            and state.get("pending") is None
        )

    def safety_node(state: ConversationState) -> Update:
        return _finish(state, safety_outcome())

    def confidential_node(state: ConversationState, config: RunnableConfig) -> Update:
        """A ticket asked for about a matter just routed confidentially: declined (AC-E1)."""
        progress = _progress(config)
        return _finish(state, hr_agent.confidential(progress, lead=CONFIDENTIAL_NO_TICKET))

    def screen_node(state: ConversationState, config: RunnableConfig) -> Update:
        """The HR Agent decides whether a possibly sensitive message is a disclosure. It stays
        confidential when the screen isn't sure, or when the classifier called it a disclosure
        and the message itself has sensitive words. When the classifier called it a disclosure
        and the screen disagrees, the HR Agent looks once more, and any doubt is confidential
        (ADR-0005 §6). Otherwise the message continues on its usual route (AC-E5)."""
        progress = _progress(config)
        classification = _classified(state)
        turn = context(state, classification)
        screen = hr_agent.screen(turn)
        labelled = classification.intent == "sensitive_disclosure"
        message = state["turns"][-1].content
        if screen.kind in SENSITIVE_KINDS or (labelled and has_sensitive_terms(message)):
            return _finish(state, hr_agent.confidential(progress))
        if labelled and hr_agent.recheck(turn).kind in SENSITIVE_KINDS:
            return _finish(state, hr_agent.confidential(progress))
        if labelled:  # the HR Agent cleared it twice: route it as the question it is
            cleared = classification.model_copy(update={"intent": "knowledge_base_question"})
            state = cast(ConversationState, {**state, "classification": cleared})
        if answers_pending(state):
            return respond_node(state, config)
        if for_agents(state) and _domain(state) == "hr":
            # Already screened: answer from the HR guides without screening again.
            turn = context(state, _classified(state))
            return _finish(state, hr_agent.answer(turn, screen, progress))
        if for_agents(state):
            return agents_node(state, config)
        return respond_node(state, config)

    def agents_node(state: ConversationState, config: RunnableConfig) -> Update:
        progress = _progress(config)
        classification = _classified(state)
        turn = context(state, classification)
        domain = _domain(state)
        if domain == "mixed":
            outcome = answer_mixed(it_agent, hr_agent, turn, progress)
        elif domain == "it":
            outcome = it_agent.handle(turn, progress)
        else:
            outcome = hr_agent.handle(turn, progress)
        return _finish(state, outcome)

    nodes = ["safety", "confidential", "screen", "agents", "respond"]
    builder.add_node("classify", classify_node)
    builder.add_node("safety", safety_node)
    builder.add_node("confidential", confidential_node)
    builder.add_node("screen", screen_node)
    builder.add_node("agents", agents_node)
    builder.add_node("respond", respond_node)
    builder.add_conditional_edges(START, start, ["classify", "safety", "respond"])
    builder.add_conditional_edges("classify", route, nodes)
    for node in nodes:
        builder.add_edge(node, END)
    return builder.compile(checkpointer=checkpointer)


def _domain(state: ConversationState) -> str:
    """The message's domain; a follow-up the classifier couldn't place stays with the agent
    that answered the previous question."""
    domain = _classified(state).domain
    if domain == "none":
        return state.get("active_domain") or "none"
    return domain


def _asks_ticket_after_confidential(
    classification: IntentResult, previous: TurnOutcome | None
) -> bool:
    """A ticket asked for about the matter SmartDesk just routed confidentially (AC-E1)."""
    return (
        previous is not None
        and previous.ticket_action == "confidential_route"
        and classification.intent == "ticket_request"
        and classification.ticket_topic != "new_problem"
    )


def _finish(state: ConversationState, outcome: TurnOutcome) -> Update:
    """The state update for a turn: the reply, the Session changes it asks for, a withheld
    Sensitive Disclosure and the agent that answered."""
    update: Update = {
        "turns": [outcome.turn],
        "outcome": outcome,
        "action": None,
        **_session(outcome, state.get("pending")),
    }
    if outcome.changes is not None and outcome.changes.mark_sensitive:
        update["sensitive_turns"] = [len(state["turns"]) - 1]  # the Employee's message
    if outcome.agent in ("it", "hr"):
        update["active_domain"] = outcome.agent
    return update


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
    if changes.ticket_result is not None:
        update["ticket_result"] = changes.ticket_result
    if changes.clear_status_view:
        update["status_view"] = None
    if changes.status_view is not None:
        update["status_view"] = changes.status_view
    return update


def _drafting_only_if_written(stage: str | None, state: ConversationState) -> str | None:
    """Accepting the offer or asking for a ticket writes a draft only once the email is known
    and no draft is open; otherwise SmartDesk just asks or shows the open draft."""
    if stage == DRAFTING and (not state.get("employee_email") or state.get("draft") is not None):
        return None
    return stage


def _progress(config: RunnableConfig) -> Callable[[str], None] | None:
    """The UI's optional progress callback, passed in the run's config (ticket 35)."""
    progress = (config.get("configurable") or {}).get("progress")
    return cast(Callable[[str], None], progress) if callable(progress) else None


def _classified(state: ConversationState) -> IntentResult:
    """The classification of the latest message (unclear if it wasn't classified)."""
    return state.get("classification") or _UNCLEAR
