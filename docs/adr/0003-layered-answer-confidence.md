# ADR-0003: Layered evidence checks decide whether SmartDesk answers or escalates

- **Status:** Accepted (2026-10-31)
- **Decision log:** D-09
- **Related:** D-08 (answer behaviour and grounding)

## Context

IK requires the agent to know when it doesn't know, never hallucinate, and escalate to ticket creation when it can't answer (brief §2.1.3; rubric A: grounding 5 marks, confidence/escalation 5 marks). D-08 additionally requires three outcomes (answered, partially answered, unanswered) and Citations that genuinely support each claim.

No single signal is reliable on its own:
- A retrieval-score threshold is cheap but uncalibrated; a high score doesn't mean the specific fact is present, and it can't detect Partial Answers.
- LLM self-assessment handles nuance but tends to over-claim sufficiency.

## Decision

Use layered checks:

1. **Retrieval-quality gate.** Missing or clearly irrelevant evidence → the question is unanswered, without asking the model to answer. A high retrieval score is *not* treated as proof that an answer is supported.
2. **Structured response.** The model returns structured output that splits the question into components, each with a coverage status (answered, partially answered, unanswered), and references to the supporting retrieved passages.
3. **Deterministic validation in application code.** Response structure is validated; every cited passage ID must be one that was actually retrieved; a claim without a valid Citation is treated as unsupported. A valid Citation ID does **not** prove the claim is supported; this is a known limit of this layer.
4. **Coverage computed by code.** Overall Answer Coverage is derived from the component statuses, then routed per the approved behaviour: full answer with Citations; Partial Answer plus Ticket offer for the rest; or honest "don't know" plus Ticket offer (D-04, D-08).
5. **Calibration.** Retrieval thresholds are set from results on a labelled Evaluation Set, not chosen as fixed numbers. When in doubt, prefer honest Escalation over an unsupported answer.
6. **Optional claim-to-evidence verification.** An independent check that each claim is supported by its cited passage is designed as a pluggable step but **not built initially**. It is added only if evaluation shows layers 1–4 don't reliably prevent unsupported claims.

## Amendment (2026-11-01, tickets 15–16)

- **Clarification layer:** the model may ask for clarification by pointing at passages; code builds the single Clarifying Question from their metadata when the options span at least two documents. Options within one document trigger **one bounded overview retry**; if that yields no cited answer, code asks a Clarifying Question listing the document's sections.
- **Clarifications carry no Answer Coverage** (`None`) and their own outcome, so they never trigger an Escalation Offer.
- **Display rules** (`answering/presentation.py`): uncovered parts named only by quoting the Employee's own words; passage-label artifacts removed unless they appear verbatim in the retrieved passages; label clean-up runs before validation, so an answer that is only an artifact becomes unanswered.

## Consequences

- The model can never upgrade a question to "answered" on its own: coverage is computed, and citations are checked against what was retrieved.
- A labelled Evaluation Set is a required deliverable: fully answered questions, Partial Answers, known Knowledge Base gaps, ambiguous questions, Out-of-Scope Requests, and Personal-vs-policy pairs. It also serves the evaluation-pipeline bonus.
- Thresholds depend on the embedding model and retrieval strategy chosen later; they must be recalibrated if either changes.
- Kept deliberately simple for the schedule: one model call per answer in the initial design.

## Alternatives considered

- **Threshold only:** can't produce Partial Answers or verify support.
- **Self-assessment only:** main hallucination risk.
- **Always-on second verification call:** strongest guarantee but doubles latency and cost; deferred until evaluation shows it's needed.
