# 17: Escalation, Personal Requests and Out-of-Scope Requests

**Priority:** P0 · **Spec:** AC-B1, AC-B2, AC-B4, AC-B5, stories 13–14, 17–21 · **Decisions:** D-01, D-02, D-04, D-08

**What to build:** An Unanswered Question, or the unanswered part of a Partial Answer, ends with an offer to create a Ticket that leads into the existing draft and confirmation flow; nothing is created without confirmation. A Personal Request gets Knowledge Base self-service guidance first, and a Ticket offer only if no guidance exists, it didn't work, or the Employee asks. An Out-of-Scope Request gets a polite explanation and redirection with no Ticket offer. Greetings and small talk are handled naturally.

**Blocked by:** 16 (split 2026-11-01: the accept-to-draft step moved to ticket 06, so this ticket no longer waits on 07)

**Status:** done (2026-11-02, approved by Owner)

- [x] The Intent Classifier adds the Personal Request and Out-of-Scope Request labels (small talk exists from ticket 15), plus a Ticket request label so an explicit request for a ticket is recognised
- [x] An Unanswered Question or a Partial Answer produces an Escalation offer, recorded in the Session with the unresolved question so ticket 06 can pre-fill the draft. _(Accepting the offer → Ticket Draft moved to ticket 06; nothing is ever created without the confirmation in ticket 07.)_
- [x] A Personal Request gets self-service guidance with Citations when available; a Ticket offer only when guidance is missing or failed, or on request
- [x] SmartDesk states that it can't access personal records or take actions on company systems
- [x] An Out-of-Scope Request never gets a Ticket offer
- [x] Scripted tests: gap question → offer recorded; Personal Request with and without guidance; out-of-scope; greeting; clarification never offers _(offer → accept → draft is tested in ticket 06)_

## Comments

**2026-11-01, split (Owner decision, option 3).** The Jira-independent parts are built here. Accepting an Escalation offer and starting the Ticket Draft moved to ticket 06; drafting and explicit confirmation stay in tickets 06–07. Not re-offering after a decline remains P1 (AC-B3, ticket 26).

**2026-11-01, implemented; awaiting review.**
- New intent labels: `personal_request`, `ticket_request`, `out_of_scope` (`routing/intents.py`). A Personal Request's search query is its general self-service question.
- Escalation offer: fixed wording appended by code; an `EscalationOffer(question, reason)` is kept in Session state for the latest turn only and read through `ApplicationService.escalation_offer`. Only the reason is logged.
- Personal Request: fixed limits statement, then cited self-service guidance (`SELF_SERVICE_INSTRUCTIONS`, given the self-service question as a non-factual hint); an offer only when guidance is missing or partial. "That didn't work" and explicit requests are `ticket_request` and get an offer (ticket 06 replaces this with the draft).
- Out-of-Scope Request: fixed polite redirection, no model text, no offer.
- Overview parts are now marked answered, so a broad question no longer leads to a false offer.

**Validation:** 155 tests; Ruff, format and Pyright clean. Real runs (14 scenarios) routed correctly. Known variance for the Evaluation Set (tickets 21–22, AC-B6): "What was my salary last month?" finds the payslips guidance in about 2 of 3 runs. KB note: no passage says the VPN uses the same password as the NovaTech account outside IT-01's scope line.

**2026-11-02, review fixes 1-7 applied (Owner approved); awaiting re-review and Owner approval.**
- Glossary: Unanswered Question and Escalation updated; new term Escalation Offer (accepting it only starts a Ticket Draft). Decision log: D-04 implementation note (ticket 17) and two D-08 notes.
- The offer keeps the original issue: `EscalationOffer(issue=Issue(question, unresolved_parts), reason, request)`. Unresolved parts are the Employee's own words, verified by code. A Ticket request, "yes" or "that didn't work" right after an answer keeps that answer's request plus the Employee's message; an older request is never carried into an unrelated one.
- The overview retry keeps the self-service safeguards (`SELF_SERVICE_TASK`); an unreliable Personal Request answer uses the "not reliable" wording.
- Engine takes an `AnswerTask`, so there's no flag argument; the offer lives only in the turn outcome; `TurnOutcome.offer_reason`; one state lookup in the service.
- Classifier: a short reply such as "no thanks" is small talk; "yes" to an offer is a Ticket request.

**Validation:** 159 tests; Ruff, format and Pyright clean. Real runs (19 scenarios, including multi-turn acceptance, failed self-service and an unrelated later request) behaved correctly. Until ticket 06, accepting an offer is answered with a second offer; ticket 06 replaces this with the Ticket Draft.

**2026-11-02, re-review fixes 1-7 applied (Owner approved); awaiting final review.**
- Glossary: new term Unresolved Request (keeps troubleshooting, not confirmations); Escalation and Escalation Offer refer to it; "Ticket offer" replaced by Escalation Offer. D-04 implementation note moved to the end of D-04 and updated.
- `UnresolvedRequest(question, coverage, unresolved_parts, follow_ups)`; `EscalationOffer(request, reason)`. Bare confirmations are filtered by a fixed word list (`is_bare_confirmation`).
- Classifier field `ticket_topic`: previous_topic / new_problem / unclear / none. Only previous_topic links to the previous turn's request; unclear asks one fixed question and offers nothing until answered.
- Responders take one `TurnContext`; offer sentence renamed `ESCALATION_OFFER_TEXT`; overview brief split into constants; no production `assert`.

**Validation:** 164 tests; Ruff, format and Pyright clean. 8 targeted real scenarios all correct: acceptance after a Partial Answer keeps the unanswered part; "didn't work" then "yes" keeps the failure but not the "yes"; a new problem after an answer starts a new request; an unclear ticket request gets one question, then links correctly; decline, direct request, out-of-scope and Personal Request unchanged. Known: "No thanks" gets a generic small-talk reply (decline handling is P1, ticket 26).

**2026-11-02, closed (Owner approved; no third review needed).** Known limitations are recorded under tickets 06, 20, 21–22 and 26.
