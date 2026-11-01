# Knowledge Base document plan

- **Document ID:** PLAN-DOCS
- **Version:** 0.1
- **Review status:** approved 2026-11-01
- **Based on:** Company Fact Sheet v0.2 (approved), verified external facts v0.2 (approved)
- **Related:** `coverage-matrix.md`, `gap-register.md`; tickets 10–13 (drafting batches)

18 documents across the four IK domains, within the 14–18 planning target (D-25). Each document is substantive and covers one coherent policy area. Sections become retrievable Chunks (D-21), so the plan doesn't split documents to raise counts.

## Planned documents

Estimated Chunks = content sections + FAQ entries (each FAQ question and answer is one Chunk).

| ID | Title | Domain | Category | Main sections | FAQ | Est. Chunks |
|---|---|---|---|---|---|---|
| IT-01 | Passwords, Account Access and MFA | IT Support | IT | Password rules; resetting your password (self-service); account lockout; setting up MFA; lost or new phone | 4 | 9 |
| IT-02 | VPN and Remote Access | IT Support | IT | When you need the VPN; installing NovaConnect on Windows, macOS and Ubuntu; connecting; common errors and fixes | 3 | 7 |
| IT-03 | Software Requests and Licences | IT Support | IT | Catalogue vs new software; how to request; approvals; turnaround times | 3 | 7 |
| IT-04 | Wi-Fi, Email and Mobile Devices | IT Support | IT | Corporate Wi-Fi; guest Wi-Fi vouchers; email on your phone (Outlook mobile, Intune enrolment) | 3 | 6 |
| IT-05 | Reporting an IT Security Incident | IT Support | IT | What counts as an incident; report immediately (ext. 2911, security@); lost or stolen device; suspicious email or link; what not to do | 3 | 8 |
| HR-01 | Leave Policy | HR Policies | HR | Leave year; casual, sick and earned leave; carry-forward; parental leave (maternity, paternity, adoption); compensatory off; public holidays; applying for leave; checking your balance (self-service) | 5 | 14 |
| HR-02 | Hybrid Working and Work From Home | HR Policies | HR | Hybrid model; anchor days; temporary full remote; home-office allowance; internet reimbursement | 3 | 7 |
| HR-03 | Expense Reimbursement | HR Policies | HR | What can be claimed; receipts; how to submit in PeopleHub; approvals; payment timing | 3 | 7 |
| HR-04 | Code of Conduct | HR Policies | HR | Principles; conflicts of interest; gifts; confidentiality of company information; annual acknowledgement | 3 | 7 |
| HR-05 | Respectful Workplace: Anti-Harassment and Confidential Reporting | HR Policies | HR | Policy statement; what sexual harassment is; the Internal Committee (POSH); how to file a complaint and timelines; confidentiality; other concerns and the Speak Up line; HR business partners; no retaliation | 4 | 12 |
| HR-06 | Employee Wellbeing and the Employee Assistance Programme | HR Policies | HR | NovaCare EAP; what it offers; confidentiality; urgent help (112, Tele-MANAS 14416); wellbeing resources | 3 | 7 |
| HR-07 | Performance Review Cycle | HR Policies | HR | Annual cycle; goal setting; mid-year check-in; ratings; increments | 3 | 7 |
| ON-01 | Your First Day and First 90 Days | Onboarding | HR | Before you join; day-one checklist; what to bring; orientation; buddy programme; probation and confirmation | 4 | 10 |
| ON-02 | Your Laptop, Equipment and Accounts | Onboarding | IT | When you get your laptop; standard models; accounts ready on day one; MFA and VPN setup on day one; returning equipment | 3 | 8 |
| ON-03 | Benefits and Insurance Enrolment | Onboarding | HR | Health insurance; parental cover; life cover; how and when to enrol; EAP | 3 | 7 |
| PAY-01 | Pay, Payslips and Salary Structure | Payroll & Compensation | HR | Payday; payroll cut-off; payslips (self-service); salary components; variable pay; Provident Fund (conservative wording, EXT-40); reporting a pay discrepancy | 4 | 11 |
| PAY-02 | Income-Tax Declaration | Payroll & Compensation | HR | Declaration window (April); choosing a regime (conservative wording, EXT-32); Form 124 (formerly 12BB, EXT-30); submitting proofs (January); what happens if you don't declare | 4 | 9 |
| PAY-03 | Employee Stock Options (ESOP) | Payroll & Compensation | HR | Eligibility; how vesting works (cliff and monthly); viewing grants in PeopleHub; exercising; leaving NovaTech | 3 | 8 |

**Totals:** 18 documents; about 151 estimated Chunks (≈ 90 section Chunks + 61 FAQ Chunks).

The estimate is above the 60–100 planning range because the FAQ sections are deliberately substantive. **Owner decision (2026-11-01):** keep the 18-document plan; FAQs are not cut just to meet the estimate. Duplication is removed during drafting (an FAQ that only restates a section is dropped or rewritten to add a genuinely different angle), and the actual Chunk count is validated at ingestion (ticket 14). The internal floor of 50 meaningful, non-redundant Chunks (C-01) is comfortably met.

**By domain:** IT Support 5 docs (≈ 37 Chunks), HR Policies 7 (≈ 61), Onboarding 3 (≈ 25), Payroll & Compensation 3 (≈ 28).

## Document template

Every KB document is a Markdown file with YAML front matter:

```yaml
---
document_id: IT-01                       # stable; never reused
title: Passwords, Account Access and MFA
domain: IT Support                       # IT Support | HR Policies | Onboarding | Payroll & Compensation
category: IT                             # IT | HR (D-13 mapping)
version: "1.0"
effective_date: "2026-04-01"
owner: NovaTech IT (fictional)
review_status: draft                     # draft | approved; only approved documents are indexed
source: "Synthetic; based on Company Fact Sheet v0.2"
external_facts: []                       # EXT-ids relied on, e.g. [EXT-01, EXT-02]
---
```

Body conventions:

1. `# Title`, then a one-paragraph **Purpose and scope**, which states what the document does **not** cover where a near-miss gap applies, in neutral wording (e.g. "This policy does not cover sabbaticals.").
2. `## Section` headings, one topic each. Section identifiers are derived from the heading text (slug), so headings are stable once approved. Renaming a heading is a version change.
3. Procedures as numbered steps; policy rules as short paragraphs or bullet lists.
4. A final `## FAQ` section with `### <question>` headings, each followed by its answer. One question and answer = one Chunk.
5. Contacts, URLs, numbers and names only from the Company Fact Sheet; legal statements only from verified external facts, using their conservative wording.
6. No real people, no phone numbers except the verified public ones (EXT-01, EXT-02) in HR-06, and no promises of anonymity beyond the channel's documented behaviour (D-14).

**Not inside KB documents:** representative retrieval questions and expected answers. Those live in a separate, non-indexed file per batch, so they can't contaminate retrieval (AC-H5, D-25).

## Storage layout (for tickets 10–14)

- `knowledge-base/documents/<domain>/` holds approved and draft KB documents (indexed when approved).
- `knowledge-base/reference/` holds the fact sheet, verified facts and safety response (never indexed).
- `knowledge-base/planning/` holds this plan, the Coverage Matrix, the Gap Register and the per-batch retrieval checks (never indexed).
