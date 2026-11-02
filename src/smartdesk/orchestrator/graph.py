"""The LangGraph conversation graph (ADR-0006).

Two nodes: "classify" the latest message, then "respond" through the plain routing table in
`routing.responders`. Business rules live in plain modules; the graph only sequences them.
Session state is checkpointed per Session (thread) in memory (D-24). The latest
`TurnOutcome` is kept in state so the Application Service can log it and read the offer made on
that turn; before it is replaced, its request is passed to the next responder as
`TurnContext.previous_request`, so an accepted offer or a "that didn't work" can keep the
original request.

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
from smartdesk.llm.provider import LLMProvider
from smartdesk.routing.intents import IntentResult, classify
from smartdesk.routing.responders import TurnContext, TurnOutcome, responders


class ConversationState(TypedDict):
    turns: Annotated[list[Turn], operator.add]
    classification: NotRequired[IntentResult]
    outcome: NotRequired[TurnOutcome]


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
]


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

    routes = responders(llm, answers)

    def classify_node(state: ConversationState) -> Update:
        return {"classification": classify(llm, state["turns"])}

    def respond_node(state: ConversationState) -> Update:
        classification = state.get("classification") or IntentResult(
            intent="unclear", search_query="", ticket_topic="none"
        )
        previous = state.get("outcome")
        context = TurnContext(
            state["turns"], classification, previous.request if previous else None
        )
        outcome = routes[classification.intent](context)
        return {"turns": [outcome.turn], "outcome": outcome}

    builder.add_node("classify", classify_node)
    builder.add_node("respond", respond_node)
    builder.add_edge(START, "classify")
    builder.add_edge("classify", "respond")
    builder.add_edge("respond", END)
    return builder.compile(checkpointer=checkpointer)
