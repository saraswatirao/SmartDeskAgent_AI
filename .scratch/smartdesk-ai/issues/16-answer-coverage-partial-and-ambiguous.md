# 16: Answer Coverage, Partial Answers and ambiguous questions

**Priority:** P0 · **Spec:** AC-A4, AC-A5, AC-A6, AC-A8, stories 8–10 · **Decisions:** D-08, D-09, ADR-0003

**What to build:** When the Knowledge Base covers only part of a question, the Employee gets the supported part with Citations, plus an explicit statement of what isn't covered. Overall Answer Coverage is computed by code from the components. Ambiguous questions get a concise overview when a few covered options clearly apply, or exactly one clarifying question when the subject is genuinely unclear.

**Blocked by:** 15

**Status:** ready-for-agent

- [ ] The coverage calculator derives answered / partially answered / unanswered from component statuses in code; the model cannot set the overall coverage
- [ ] A Partial Answer names the unanswered parts explicitly, in plain language that separates known, unknown and partially known
- [ ] Ambiguous with a few covered options → overview; unclear subject or intent → exactly one clarifying question; never a guess
- [ ] The coverage result is exposed to the routing step so ticket 17 can attach the Escalation offer
- [ ] Unit tests for the coverage calculator; scripted tests for a Partial Answer, an overview, and a clarifying question
