# 25: [P1] Ragas metrics and full evaluation report

**Priority:** P1 · **Spec:** AC-I3 (Ragas), AC-I4, AC-I5, AC-B6, AC-E6 · **Decisions:** D-22

**What to build:** The evaluation report adds Ragas faithfulness and answer relevancy, per-category reporting (Personal-vs-policy pairs; policy vs routine HR vs Sensitive Disclosure vs Safety Emergency), and progress against the provisional targets; the Evaluation Set expands toward 100–120 cases if time permits.

**Blocked by:** 23

**Status:** ready-for-agent

- [ ] Pinned Ragas version works with Python 3.12 and the other dependencies
- [ ] Faithfulness and answer relevancy are reported, backed by a manual review of a sample
- [ ] Per-category results with sample sizes; safety results described as evidence on a finite set, not a guarantee
- [ ] Progress against the 90% routing and 90% retrieval targets is reported
- [ ] Ragas runs stay outside default CI
