# 10: Knowledge Base batch: IT Support

**Priority:** P0 (content track) · **Spec:** AC-H1, AC-H2, AC-H5, AC-H6, AC-H9, AC-H10 · **Decisions:** D-10, D-13, D-25

**What to build:** Realistic NovaTech IT Support documents drafted from the approved Company Fact Sheet and document plan, each with metadata, an FAQ section, and representative retrieval questions with expected answers, deliberately omitting this domain's Gap Register topics. Covers password reset, VPN, software requests, MFA, guest Wi-Fi and mobile email; the IT security-incident reporting procedure with urgent instructions; and password and VPN self-service.

**Blocked by:** 03

**Status:** done (2026-11-01, approved by Owner)

- [x] Every Coverage Matrix topic for this domain is covered by substantive, realistic content (no padding or repetitive FAQs)
- [x] Every value, name, contact and URL matches the Company Fact Sheet; no contradictions with other batches
- [x] This domain's Gap Register topics are intentionally absent, or only partly covered for near-misses
- [x] Each document has the agreed metadata, including `review_status`, plus representative questions and expected answers
- [x] The Owner has reviewed the batch and marked the approved documents as `approved`

## Comments

**2026-11-01, drafted.** IT-01 to IT-05 in `knowledge-base/documents/it-support/` (all `review_status: draft`), plus `knowledge-base/planning/retrieval-checks/it-support.md`. 22 sections + 13 FAQ = about 35 Chunks; 3 FAQs that only repeated a section were removed. Automated checks: front matter complete; every email, URL and extension matches the Fact Sheet; no gap keywords; no phone numbers. Awaiting Owner review.

**2026-11-01, approved.** Owner refinements: IT-05 no longer guarantees remote protection of lost devices; the URL validator false positive is fixed; gaps will be verified through RAG evaluation, not keyword checks alone.
