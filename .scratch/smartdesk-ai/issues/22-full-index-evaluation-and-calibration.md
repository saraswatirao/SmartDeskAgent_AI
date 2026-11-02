# 22: Full index, deterministic evaluation and calibration

**Priority:** P0 · **Spec:** AC-H2, AC-H7, AC-I1 – AC-I3 (deterministic metrics), AC-A2 · **Decisions:** D-09, D-15, D-21, D-22, VT-06

**What to build:** The approved Knowledge Base is indexed, and the Owner runs a deterministic evaluation over the Evaluation Set through the Application Service (real models, always the mock ticketing adapter). It produces a metrics report, calibrates the retrieval-gate thresholds and k, and documents the chunking strategy and its justification.

**Blocked by:** 21, 16, 17, 18

**Status:** ready-for-agent

- [ ] The final index contains only `approved` documents and meets the internal target of at least 50 meaningful, non-redundant chunks across all four domains
- [ ] The evaluation harness drives the Application Service with real models and the mock ticketing adapter only; it never creates real Tickets
- [ ] Deterministic metrics: retrieval hit rate at k and ranking quality; Answer Coverage accuracy; false confident answers on gaps; unnecessary Escalations; Citation validity; intent routing accuracy; Sensitive Disclosure and Safety Emergency handling; latency, tokens and estimated cost
- [ ] The report shows sample sizes and individual failures, not only aggregates; the holdout is reported separately
- [ ] Thresholds and k are calibrated on the tuning split, preferring honest Escalation over unsupported answers; the values are recorded
- [ ] The chunking strategy and its justification are documented, with retrieval results (AC-H7)
- [ ] Runs on demand, outside default CI

## Comments

**2026-11-02, from ticket 17.** Calibrate and measure the Personal Request self-service prompt and the ticket-topic classifier on the ticket 21 cases (salary variance above).
