# ADR-0006: LangGraph with structured intent classification and deterministic routing

- **Status:** Accepted (2026-10-31); checkpoint storage backend open; §5 and §6 amended by [ADR-0008](0008-bounded-it-and-hr-specialist-agents.md) (2026-11-04)
- **Decision log:** D-20
- **Related:** ADR-0002 (confirmation gate), D-11 (sessions), D-14 (safety), D-15 (IT/HR boundaries)

## Context

Orchestration and routing are graded (rubric D: intent detection, multi-turn flow, out-of-scope handling; 15 marks). The design must also enforce rules already approved: Ticket creation only through the code-enforced confirmation gate; one active draft with interruption handling; Safety Emergencies first; clarification instead of guessing; and IT/HR boundaries that could later become specialised agents. The portfolio goal values visible agent orchestration.

## Decision

1. **LangGraph**, with compatible versions pinned, as the orchestration framework. An explicit state graph covers routing, multi-turn conversation, Ticket drafting, approval and status retrieval.
2. **Structured intent classification + deterministic routing.** A model call returns structured intents (multiple per message where present); application code routes using Session state.
   - Safety-sensitive requests get priority handling, with safeguards when classification is uncertain (prefer the safe route).
   - Draft-aware handling: while a Ticket Draft is pending, messages are interpreted in that context; an ambiguous "yes" after an interruption never creates a Ticket.
   - Uncertain intent triggers a clarifying question, not an assumption.
3. **No unrestricted LLM tool calls for Ticket creation:** creation happens only through the application-controlled confirmation gate (ADR-0002).
4. **Framework independence:** critical business rules live outside LangGraph-specific nodes, in plain modules that nodes call: confirmation gate, priority and category rules, Answer Coverage computation, Citation validation, and the ticketing interface.
5. **Small graph:** few, meaningful nodes. No separate node or agent per intent label.
   - *Amended by ADR-0008:* the graph now has six nodes: `classify`, `safety`, `confidential`, `screen`, `agents` and `respond`.
   - Each node is a routing step (safety first, the confidential route, the disclosure screen, the specialists), not one node per intent label.
6. **IT/HR specialisation stays possible** (e.g. as future sub-graphs) without separate agents in the initial implementation.
   - *Amended by ADR-0008:* specialisation is now implemented as two bounded Specialist Agents (the IT Agent and the HR Agent), called from the `agents` and `screen` nodes. They are plain classes, not sub-graphs, and they can be switched off with `SMARTDESK_AGENTS`.
   - The business rules stay in plain modules, as in §4.
7. **Session persistence** uses LangGraph checkpointing. The **storage backend is open**: start with the simplest suitable option; commit to SQLite or another database only once session-state requirements and the deployment approach are settled.

## Consequences

- Routing decisions are testable against the Evaluation Set; the model's freedom is confined to classification and answer generation.
- One extra model call per turn for classification; measured against the soft latency targets (D-16). Merging classification and answering for simple turns is a possible measured optimisation, not the starting point.
- LangGraph versions must be pinned and checked for compatibility with Python 3.12 and other dependencies (D-17).

## Alternatives considered

- **Plain Python state machine + function calling:** maximal control, but state persistence and graph structure would be hand-built, with a weaker orchestration signal.
- **OpenAI Agents SDK:** built-in handoffs and guardrails, but vendor-tied and less explicit control flow.
- **CrewAI / AutoGen:** designed for open-ended collaboration; too loose for a deterministic help-desk flow.
- **Free tool-calling agent loop:** flexible but unpredictable; hard to guarantee safety-first routing, no-ticket-for-out-of-scope, and testability.
