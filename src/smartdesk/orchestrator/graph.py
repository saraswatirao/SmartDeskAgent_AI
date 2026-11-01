"""Minimal LangGraph conversation graph (ADR-0006).

The graph is kept small and framework-specific code stays here; business rules will live in
plain modules that nodes call. Session state is checkpointed per Session (thread) in memory
(D-24).
"""

import operator
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from smartdesk.llm.provider import LLMProvider, Turn


class ConversationState(TypedDict):
    turns: Annotated[list[Turn], operator.add]


def build_graph(llm: LLMProvider, checkpointer: InMemorySaver) -> CompiledStateGraph[Any]:
    def respond(state: ConversationState) -> dict[str, list[Turn]]:
        text = llm.reply(state["turns"])
        return {"turns": [Turn(role="assistant", content=text)]}

    builder = StateGraph(ConversationState)
    builder.add_node("respond", respond)
    builder.add_edge(START, "respond")
    builder.add_edge("respond", END)
    return builder.compile(checkpointer=checkpointer)
