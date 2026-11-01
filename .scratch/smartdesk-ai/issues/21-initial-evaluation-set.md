# 21: Initial Evaluation Set

**Priority:** P0 (content track) · **Spec:** AC-I1, AC-I2, AC-B6 (cases), AC-E6 (cases) · **Decisions:** D-09, D-22, D-25

**What to build:** About 40–60 high-quality labelled scenarios written against the approved Knowledge Base and Gap Register, plus a small holdout that is never used for tuning, stored as version-controlled data with fictional, sanitised content only.

**Blocked by:** 03, 10, 11, 12, 13

**Status:** ready-for-agent

- [ ] Cases cover all four domains, fully answered questions, Partial Answers, known gaps and near-misses, ambiguous requests, Personal-vs-policy pairs, routing, Out-of-Scope Requests, Sensitive Disclosures, and Safety Emergencies
- [ ] Each case is labelled with expected intent, expected Answer Coverage, expected handling, and expected source documents or sections (not only chunk IDs)
- [ ] A holdout subset is marked and excluded from threshold and prompt tuning
- [ ] No real personal data; sensitive cases are sanitised
- [ ] The Owner has reviewed the labels

## Comments

**2026-11-01, from ticket 16:** include broad-question cases (e.g. "What is the leave policy?", "What benefits do I get?") labelled with the options an overview should cover, plus same-document and cross-document ambiguity cases. Overview quality is model-dependent and can only be checked by evaluation.
