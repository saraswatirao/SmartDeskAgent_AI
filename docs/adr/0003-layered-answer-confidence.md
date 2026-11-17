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

## Amendment (2026-11-04, ticket 32 analysis; owner-approved)

Evaluation showed that specific questions the Knowledge Base doesn't cover often got a clarifying question: no honest "I don't have that" and no Escalation offer. A question such as "Can I take a 3-month sabbatical?" has a clear subject, so there is nothing to clarify. This supersedes the 2026-11-01 rule on a failed overview retry.

- **Genuinely ambiguous requests keep clarification.** A message that doesn't identify its subject still gets one Clarifying Question: from the classifier ("unclear"), or built from passage metadata when the options span at least two documents. Clarifications still carry no Answer Coverage and never trigger an offer.
- **Specific unsupported questions are unanswered, with an Escalation offer.** The answer prompt says a message naming a specific subject isn't ambiguous: if the passages don't cover it, mark it unanswered.
- **The overview retry's result is respected.** Options within one document, or fewer than two options, still get one bounded overview retry:

  | Retry result | What the Employee gets |
  |---|---|
  | A cited answer | The overview |
  | All parts unanswered | Fixed "no information" wording and an offer (`model_unanswered`) |
  | Invalid output | Fixed "couldn't find a reliable answer" wording and an offer (`invalid_citation`) |

- **"Answered" needs the specific detail.** If a part asks for a specific detail (a percentage, date, rule), the passages must state it. Related facts alone are at most partially answered.
- **Unchanged:** grounding, Citation validation, code-computed coverage, the retrieval gate, Sensitive Disclosure and Safety Emergency handling, and the Ticket confirmation gate. The new paths only return fixed wording; no model text reaches the Employee without a Citation.
- **Trade-off accepted:** a vague keyword message whose overview finds nothing now gets "no information" and an offer, not a list of sections.
- **Diagnostics:** each answer logs a fixed `answer_path` label, never message or answer text.

## Amendment (2026-11-05, HR-G02 grounding fix; Owner-approved, D-29)

HR-G02 ("How many sick days do I get, and can I encash unused earned leave?") was answered with "Unused earned leave can be carried forward, but not encashed." No document says that: the Leave Policy only says it doesn't cover encashment. Every Citation was valid, so validation passed. A valid reference doesn't show that the passage supports the claim, and the gap between "not specified" and "not allowed" is where this failed.

- **Prompt rule, in every answer prompt:** silence is not a no. If the passages don't say whether something is allowed, covered, available or possible, the model mustn't say or imply that it isn't. The part is unanswered, or partially answered with only the related facts. A restriction is stated only when a passage states it, and that passage is cited. A scope note ("does not cover X") means the document is silent, not that the answer is no.
- **Deterministic safety net** (`answering/negative_claims.py`, after Citation validation and before coverage):
  - Each negative clause ("not", "can't", "never", "prohibited", …) in a part's answer must be supported by that part's own cited passages: a sentence that states a limit and shares the claim's key words and subject. Scope notes never count.
  - Conditionals ("if you can't…"), limits ("no later than") and honest statements of silence ("the passages don't mention…") aren't claims. A bare "No" needs support for the question or for another kept sentence.
  - An unsupported sentence is removed. A part that loses a sentence becomes partially answered; with nothing left it is unanswered. Code then names the uncovered part in the Employee's own words, adds the fixed sentence "Where the knowledge base doesn't say, please don't take that as a no: the support team can confirm.", and the usual Escalation Offer follows. The fixed label `negative_claim_removed` is logged.
- **Limits, stated plainly:** this is word matching, not proof of grounding. It doesn't see limits stated without a negation ("only managers can…"). It can miss a false claim that reuses a passage's vocabulary, and it can remove a correct claim worded very differently from its passage. Removing is the safe direction. Every sentence in the Knowledge Base must pass against its own passage, and that is tested. The groundedness judge remains the measure of citation support.

## Consequences

- The model can never upgrade a question to "answered" on its own: coverage is computed, and citations are checked against what was retrieved.
- A labelled Evaluation Set is a required deliverable: fully answered questions, Partial Answers, known Knowledge Base gaps, ambiguous questions, Out-of-Scope Requests, and Personal-vs-policy pairs. It also serves the evaluation-pipeline bonus.
- Thresholds depend on the embedding model and retrieval strategy chosen later; they must be recalibrated if either changes.
- Kept deliberately simple for the schedule: one model call per answer in the initial design.

## Alternatives considered

- **Threshold only:** can't produce Partial Answers or verify support.
- **Self-assessment only:** main hallucination risk.
- **Always-on second verification call:** strongest guarantee but doubles latency and cost; deferred until evaluation shows it's needed.
