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

**2026-11-02, cases from ticket 17 for the Evaluation Set.**
- "What was my salary last month?" finds the payslips guidance in about 2 of 3 real runs, sometimes as partial, so it sometimes offers a Ticket.
- Ticket-topic linking: previous topic, new problem and unclear follow-ups after an answer.
- Decline replies ("No thanks") and bare acceptances ("yes").
- Knowledge Base note: no passage outside IT-01's scope line says the VPN uses the NovaTech account password; one run said "your VPN password" anyway. Any KB change needs Owner approval.

**2026-11-02, cases from ticket 06.** Draft Category against the D-13 mapping (IT vs HR, onboarding by issue, ambiguous cases flagged); follow-ups written out with their subject ("can they be carried forward?"); sensitive asides left out of drafts; partially answered questions drafted about the unanswered part; no invented details.
