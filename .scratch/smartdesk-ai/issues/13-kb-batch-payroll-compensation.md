# 13: Knowledge Base batch: Payroll & Compensation

**Priority:** P0 (content track) · **Spec:** AC-H1, AC-H2, AC-H5, AC-H6, AC-H9, AC-H10 · **Decisions:** D-10, D-25

**What to build:** Realistic NovaTech Payroll & Compensation documents drafted from the approved Company Fact Sheet and document plan, each with metadata, an FAQ section, and representative retrieval questions with expected answers, deliberately omitting this domain's Gap Register topics. Covers the payday schedule, the tax declaration process, salary structure and stock-option vesting, plus payslip self-service.

**Blocked by:** 03

**Status:** done (2026-11-01, approved by Owner)

- [x] Every Coverage Matrix topic for this domain is covered by substantive, realistic content (no padding or repetitive FAQs)
- [x] Every value, name, contact and URL matches the Company Fact Sheet; any Indian tax or statutory statement matches the verified external facts
- [x] This domain's Gap Register topics are intentionally absent, or only partly covered for near-misses
- [x] Each document has the agreed metadata, including `review_status`, plus representative questions and expected answers
- [x] The Owner has reviewed the batch and marked the approved documents as `approved`

## Comments

**2026-11-01, drafted.** PAY-01 to PAY-03 in `knowledge-base/documents/payroll-compensation/` (all `review_status: draft`), plus `knowledge-base/planning/retrieval-checks/payroll-compensation.md`. 15 sections + 5 FAQ = about 20 Chunks; 4 duplicate FAQs removed. Conservative wording: default tax regime (EXT-32 pending), statutory PF with no rate (EXT-40 pending), salary-structure proportions labelled as NovaTech policy, no tax advice; Form 124 named (EXT-30 verified). Validator: no issues. Awaiting Owner review.

**2026-11-01, approved with refinements.** PAY-02 now explains that undeclared claims can't be considered, but that payroll applies current law with the information it has (not all reliefs are lost). PAY-03 limits the 90-day exercise window to vested, exercisable options, subject to grant terms; no rules for unvested options.
