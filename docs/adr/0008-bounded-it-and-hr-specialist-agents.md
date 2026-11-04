# ADR-0008: Bounded IT and HR Specialist Agents inside the LangGraph graph

- **Status:** Accepted (2026-11-04)
- **Decision log:** D-28
- **Amends:** ADR-0006 §5 and §6 (graph size, no separate agents), ADR-0007 §4 (no domain filters)
- **Related:** D-15 (bonus priorities), ADR-0002 (confirmation gate), ADR-0003 (answer confidence), ADR-0005 (Sensitive Disclosures), tickets 18 and 33

## Context

IK offers bonus marks for a multi-agent architecture with specialised IT and HR sub-agents (D-15, conditional stretch). The portfolio goal also values visible agent orchestration. Two constraints carried over from earlier decisions:

- The mandatory flows (answering, Escalation, Ticket Status Check) must stay predictable and testable.
- Ticket creation must stay behind the code-enforced confirmation gate (ADR-0002).

Ticket 18 (Sensitive Disclosures and Safety Emergencies) also needed a specialist judgement: whether an HR message is a policy question, a routine issue or a possible disclosure. A keyword list alone can't make that call.

The mandatory flows were stable by ticket 35, so the stretch became affordable.

## Decision

1. **Two Specialist Agents, the IT Agent and the HR Agent.**
   - They are plain Python classes that the graph's nodes call. They aren't autonomous loops.
   - Each makes **one structured decision call** per message (IT triage, HR screen), then acts on it in code.
   - They have no free tool calling, and they can't create Tickets. At most, the IT Agent starts a Ticket Draft through the existing draft flow.
2. **The IT Agent's bounded decisions** (one triage call):
   - **Kind of message.** It decides whether this is a how-to question or a problem report, and whether the Employee explicitly asked for a Ticket.
   - **Explicit request.** It starts the Ticket Draft at once and adds the Triage Notes.
   - **Otherwise, self-service first.** It answers from the IT guides first. If an Escalation Offer follows, it asks for the facts the Support Team would need that are still missing: device, error message, when it started, what was tried, impact.
   - **Priority signal.** This goes only into the Triage Notes. The draft's priority still starts at Medium (D-13).
3. **The HR Agent's bounded decisions** (one screen call):
   - It classifies the message as a policy question, a routine HR issue, a Sensitive Disclosure, or uncertain.
   - **Disclosure or uncertain:** the message goes to the confidential route (ADR-0005).
   - **Disagreement:** when the classifier labelled the message a disclosure and the screen disagrees, the HR Agent takes **one second look**. Any doubt in that second look also goes to the confidential route (ADR-0005, 2026-11-04 amendment).
4. **One bounded retry per agent.** If retrieval finds nothing (`no_evidence`), the agent searches once more with its own wording. It keeps that result only if it answers or partly answers the question, never just a Clarifying Question. There are no other loops.
5. **Mixed Questions.** The classifier splits a message that covers both domains into one standalone question per domain. Each Specialist Agent answers its own part from its own guides. The parts are merged conservatively: an unanswered part is named, and the coverage is the weaker of the two.
6. **Domain preference in retrieval** (amends ADR-0007 §4). An agent *prefers* its Knowledge Base Category: it gets the top-k of that Category plus up to two chunks from anywhere. So a question that crosses domains still finds its other half. There's no exclusive domain filter.
7. **Graph shape** (amends ADR-0006 §5). The nodes are `classify`, `safety`, `confidential`, `screen`, `agents` and `respond`.
   - The routing order is fixed: Safety Emergency → ticket asked for right after a Sensitive Disclosure → possible disclosure → agents → the original routing tables.
   - The safety pre-screen is deterministic and runs before any model call.
8. **What doesn't change.**
   - The confirmation gate, the Creation-Request Ledger, the Jira adapter, the Ticket Status Check and the UI are untouched.
   - Answer Coverage, Citation validation and the Escalation Offer rules (ADR-0003) apply to every agent answer.
9. **Feature flag.** `SMARTDESK_AGENTS` (on by default) switches the agents off. The original single answer path then handles every question. Safety and Sensitive Disclosure handling are core (ticket 18) and stay on either way.

## Consequences

- The IK bonus criterion (specialised IT and HR sub-agents) is met with bounded, testable components rather than an open-ended agent loop.
- **More model calls per turn:**
  - one triage or screen call per agent turn;
  - sometimes a retry or the HR second look;
  - for Mixed Questions, two answer calls.

  Latency and routing accuracy must be measured on the Evaluation Set (tickets 21–22). Until then, Ticket 33's routing-accuracy criterion stays open.
- Two vocabularies for domains exist side by side: the classifier's `it`/`hr`/`mixed` and the Knowledge Base Category `IT`/`HR`. A follow-up may unify them.
- When a Sensitive Disclosure is mentioned in passing alongside an IT problem, the whole message takes the confidential route. The Employee is asked to describe the IT part again (safe, but one extra step).

## Alternatives considered

- **A single tool-calling agent loop:** flexible, but it can't guarantee safety-first routing, that out-of-scope requests never get a Ticket, or that creation goes only through the gate.
- **A supervisor framework with handoffs (OpenAI Agents SDK, CrewAI, AutoGen):** more visible "multi-agent" behaviour, but vendor-tied or too loose for a deterministic help desk (see ADR-0006).
- **Separate LangGraph sub-graphs per domain:** more structure than two bounded classes need, with no behavioural gain.
- **No agents:** the simplest option, but it gives up the bonus and leaves the HR disclosure judgement to keywords.
