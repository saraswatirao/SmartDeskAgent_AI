# 15: Grounded Knowledge Base answers with Citations

**Priority:** P0 · **Spec:** AC-A1, AC-A2, AC-A3, AC-A7, stories 1–7, 11, 12 · **Decisions:** D-08, D-09, ADR-0003

**What to build:** An Employee asks a Knowledge Base question and gets either a grounded answer with Citations to the retrieved policy sections, or an honest "I don't have that information" when the retrieval-quality gate finds no relevant evidence. An answer whose Citations aren't among the retrieved passages is never shown.

**Blocked by:** 14, 06

**Status:** ready-for-agent

- [ ] The Intent Classifier adds the Knowledge Base question label
- [ ] Retrieval-quality gate: missing or clearly irrelevant evidence → unanswered, with no answer generated; thresholds configurable (calibrated in ticket 22)
- [ ] Structured answer generation returns components with text, status and cited passage IDs
- [ ] The Citation validator rejects any cited ID that wasn't retrieved this turn; a claim without a valid Citation is treated as unsupported; an invalid answer is never displayed
- [ ] Company-specific facts come only from retrieved content; tone is polite, professional and empathetic
- [ ] The UI shows Citations (document title and section) with each answer
- [ ] Scripted tests with the fake model cover a grounded answer, a gap question, and an invalid-Citation rejection
