# 15: Grounded Knowledge Base answers with Citations

**Priority:** P0 · **Spec:** AC-A1, AC-A2, AC-A3, AC-A7, stories 1–7, 11, 12 · **Decisions:** D-08, D-09, ADR-0003

**What to build:** An Employee asks a Knowledge Base question and gets either a grounded answer with Citations to the retrieved policy sections, or an honest "I don't have that information" when the retrieval-quality gate finds no relevant evidence. An answer whose Citations aren't among the retrieved passages is never shown.

**Blocked by:** 14 (re-ordered 2026-11-01: no longer blocked by 06, see below)

**Status:** done (2026-11-01, approved by Owner)

- [x] The Intent Classifier is introduced here (moved from ticket 06) with structured labels: Knowledge Base question, greeting or small talk, unclear; uncertain intent gets a clarifying question
- [x] Retrieval-quality gate: missing or clearly irrelevant evidence → unanswered, with no answer generated; thresholds configurable (calibrated in ticket 22)
- [x] Structured answer generation returns components with text, status and cited passage IDs
- [x] The Citation validator rejects any cited ID that wasn't retrieved this turn; a claim without a valid Citation is treated as unsupported; an invalid answer is never displayed
- [x] Company-specific facts come only from retrieved content; tone is polite, professional and empathetic
- [x] The UI shows Citations (document title and section) with each answer
- [x] Scripted tests with the fake model cover a grounded answer, a gap question, and an invalid-Citation rejection

## Comments

**2026-11-01, re-ordered (Owner decision).** Ticket 06 waits on Jira (ticket 04), so this ticket introduces the Intent Classifier itself. Ticket 06 now extends it with the ticket-related labels instead of creating it.

**2026-11-01, implemented and review fixes 1-9 applied (Owner approved).** Intent Classifier (`routing/intents.py`) with `knowledge_base_question` / `small_talk` / `unclear` and a standalone `search_query` used only for retrieval (the Employee's own words are always searched as well; the rewrite is never shown). Answer engine (`answering/`): merged retrieval, sorted hits, retrieval-quality gate (`SMARTDESK_RETRIEVAL_MIN_SCORE`, provisional 0.35, calibrated in ticket 22), passages wrapped as untrusted data with tag-stripping, structured generation, deterministic validation (unknown label → whole answer rejected; uncited or blank claims → unanswered), code-computed coverage, fixed wording for uncovered parts (no uncited model text). Two-node graph (classify → respond) with a plain routing table; one privacy-safe `turn_completed` log per turn with session and request IDs, intent, coverage, outcome, retrieved and cited passage IDs. Checkpoint types registered explicitly with LangGraph (no "unregistered type" deserialisation). UI shows Citations. Ticket 16 re-scoped explicitly (see that ticket).

**Validation:** 111 tests (prompt injection, invented citation, uncited claim, blank answer, Partial Answer, follow-up retrieval, rewrite never shown, logging, multi-turn restore); Ruff, format and Pyright clean. Real runs with gpt-4o-mini and the real index: 4 IK examples grounded and cited; follow-ups answered with context; 4 gap or near-miss questions refused (3 by the gate, 1 by the model); Partial Answer with fixed wording; cited passages were a subset of retrieved passages in every turn; latency 0.9–3.0 s. Awaiting Owner review.
