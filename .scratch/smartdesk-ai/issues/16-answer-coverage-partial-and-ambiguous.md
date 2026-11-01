# 16: Answer Coverage, Partial Answers and ambiguous questions

**Priority:** P0 · **Spec:** AC-A4, AC-A5, AC-A6, AC-A8, stories 8–10 · **Decisions:** D-08, D-09, ADR-0003

**What to build:** When the Knowledge Base covers only part of a question, the Employee gets the supported part with Citations, plus an explicit statement of which part isn't covered, without showing any model-written text that lacks a Citation. Ambiguous questions get a concise overview when a few covered options clearly apply, or exactly one clarifying question when the subject is genuinely unclear. The Answer Coverage result is available to routing so ticket 17 can attach the Escalation offer.

**Blocked by:** 15

**Status:** done (2026-11-01, approved by Owner)

**Scope change (2026-11-01, Owner-approved review fix 9 on ticket 15).** Ticket 15 delivered two of this ticket's original items, with tests:
- the coverage calculator (`answering.coverage.compute_coverage`, code-computed, unit-tested; AC-A4);
- a basic Partial Answer: cited parts shown, plus a fixed "Part of your question isn't covered" sentence, with no uncited model text (scripted test).

This ticket keeps every remaining responsibility from the approved spec (AC-A5, AC-A6, AC-A8, stories 8–10):

- [x] The coverage calculator derives answered / partially answered / unanswered from component statuses in code; the model cannot set the overall coverage _(delivered and tested in ticket 15)_
- [x] A Partial Answer **names** the unanswered parts explicitly, in plain language that separates known, unknown and partially known, **without showing uncited model-written text**. For example, name a part only by quoting words that appear in the Employee's own message, or use another approach that can be verified in code.
- [x] Ambiguous with a few covered options → concise overview with Citations; unclear subject or intent → exactly one clarifying question; never a guess
- [x] The coverage result is exposed to the routing step so ticket 17 can attach the Escalation offer. _(`TurnOutcome.answer_coverage` exists from ticket 15; this ticket confirms it is what routing uses.)_
- [x] Scripted tests for naming the unanswered parts, an overview, and a clarifying question _(coverage unit tests and the basic Partial Answer test already exist from ticket 15)_

## Comments

**2026-11-01, implemented and review fixes 1-9 applied (Owner approved).**
- `answering/presentation.py` holds all display rules:
  - whole-word quoting of the Employee's own words, keeping their original casing;
  - removal of label artifacts in any common form, while genuine Knowledge Base terms such as a priority "(P1)" are kept;
  - clarifying questions built from passage metadata;
  - gap wording kept in one map.
- The engine strips label artifacts before validation.
- **Clarification:** needs options from at least 2 documents. Options within one document get one bounded overview retry; if that fails, a clarifying question lists the document's sections.
- **Clarifications have no Answer Coverage** (`None`). `routing.responders.needs_escalation_offer` returns true only for unanswered or partially answered Knowledge Base answers.
- Documented in `GLOSSARY.md` (Clarifying Question), the D-08 implementation note and the ADR-0003 amendment. Broad-question and ambiguity cases were noted for the Evaluation Set (ticket 21).

**Validation:**
- 140 tests; Ruff, format and Pyright clean.
- Real runs:
  - broad questions now give rich, cited overviews;
  - same-document "ambiguity" was answered as a cited overview (the fallbacks are covered by tests);
  - cross-document vagueness got one clarifying question;
  - follow-ups, partial and unsupported questions all correct;
  - **0 clarifications would offer a ticket**;
  - no label artifacts; cited passages were a subset of retrieved ones in every turn.
- Awaiting Owner review.
