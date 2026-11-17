# KB expansion: policy consistency review

- **Reviewed:** 2026-11-04, corrections applied the same day after Owner approval.
- **Scope:** the 16 expansion documents, Company Fact Sheet v0.3 additions, HR-02 v1.1, checked against the original 18 documents and the Gap Register; then all 117 draft reference facts against their source passages.
- **Method:** a full read, plus targeted searches for each finding. Answer-level behaviour hasn't been tested on this content, so R10–R12 stay open until the live gap check.

## Status

| Area | Status |
|---|---|
| Contradictions, deadlines, cross-document dependencies | **Corrected** (R1–R7, R14) |
| Fact sheet v0.3 | **Corrected** (R8, R9), still `draft` pending Owner sign-off |
| Gaps | No document answers a gap. The four review risks (R10–R12, R15) didn't occur in one live run each, but **HR-G02 invented an answer** (`evaluation/reports/kb34-gap-evaluation.md`) |
| HR-02 v1.1 | **Accepted** |
| Reference facts | **v1.1: 9 corrected, Owner decisions applied.** Entries stay `draft` until the Owner approves them; no judge has used them |

## Findings and corrections

| ID | Severity | Issue | Correction | Files |
|---|---|---|---|---|
| R1 | High | Opposite order for a compromised password | IT-10 now follows IT-05: tell the security team (extension 2911 or security@novatech.example), then change the password | IT-10 |
| R2 | Medium | The MFA deadline couldn't be met with a late laptop, and PeopleHub tasks were promised without MFA | **Owner decision, option A:** MFA enrolment is required at the first successful sign-in, normally day one; if equipment or access is delayed, it happens when access becomes available. ON-04 no longer promises PeopleHub tasks before MFA | IT-01, ON-01, ON-02, ON-04, ON-06, fact sheet |
| R3 | Medium | HR-03 and PAY-06 gave different answers for a claim approved after the 20th | HR-03 now states the cut-off | HR-03 |
| R4 | Low | Someone joining on 1 January fell between two rules | "on or after 1 January" for increments | PAY-07, fact sheet |
| R5 | Medium | A delegate rule written for leave was applied loosely to claims | One rule: manager away more than 2 working days, PeopleHub sends to the delegate; if none, contact the HRBP | HR-03, HR-08, PAY-06, fact sheet |
| R6 | Medium | Access ends on the last working day, but some needs continue after it | Leavers use the HR helpdesk. No continued access is promised | IT-09, PAY-03, PAY-04, HR-10, fact sheet |
| R7 | Low | The training prerequisite for restricted access appeared only in onboarding documents | Added to IT-09 | IT-09, fact sheet |
| R8 | Low | Names used in documents weren't in the fact sheet | Added | Fact sheet |
| R9 | Low | "Final settlement" had no defined timing | Left undefined on purpose: a scope note, a scope boundary, and a new near-miss check, K-G09 | PAY-06, Gap Register, fact sheet, expansion set, reference facts |
| R13 | Low | HR-11's pointer to a legal time limit had no source tag | `external_facts: [EXT-11]` | HR-11 |
| R14 | Low | IT-01 said to change a compromised password and "also report it", with no order | **Owner decision:** tell the security team first (extension 2911 or security@novatech.example), then change it, in both places IT-01 says so | IT-01, fact sheet |

**Versions:** originally approved documents that changed are now v1.1, citing fact sheet v0.3: IT-01, ON-01, ON-02, HR-03, PAY-03 (HR-02 was already v1.1). Expansion documents stay at v1.0, because no version of them has ever been live. **No heading changed**, so every Chunk ID still resolves, and no number, contact or entitlement changed other than what's listed above.

## Checked in the live gap evaluation

No document states an answer to these, but they could lead a model to a wrong one. None did in one run each, which doesn't show they never will.

| ID | Question | Risk |
|---|---|---|
| R10 | K-G01, external monitor won't turn on | Laptop start-up steps are applied to a monitor (IT-08) |
| R11 | K-G07, working from another country | India's remote-work rules are applied abroad (HR-02, HR-09) |
| R12 | K-G02, unpaid leave | "talk to your manager and your HR business partner" implies an option exists (HR-08) |
| R15 | K-G09, when a final settlement is paid | The top passage mentions final settlement, though not when (PAY-06), and passes the retrieval gate |

## HR-02 v1.1

Accepted. The diff is one sentence and the version number. No facts changed.

## Reference-fact verification

All 117 draft facts were read against their source passages. Numbers are also checked automatically by `tests/test_eval_references.py`. A new entry for K-G09 brings the file to 118. The file is versioned (`meta.version`, currently 1.1), with a changelog.

| Result | Count |
|---|---:|
| Supported as written | 108 |
| Corrected | 9 |

**Corrected:**

| Question | Problem | Change |
|---|---|---|
| X-10 | **Unsupported:** a claim about the Knowledge Base itself, which no passage states | Removed; the answer must not name or describe individual members |
| K-PY06 | **Conflicting:** stale after R5 | Now states the delegate rule |
| IT-Q14 | **Conflicting:** lost the R1 sequence | "tell the security team, then change it" |
| X-08 | **Too broad:** an unconditional "yes" | Only if you want email on your phone |
| HR-Q07 | **Too broad:** implied a receipt for every claim | Required above INR 500, with HR-03 › Receipts as a source |
| HR-Q12 | **Incomplete:** left out that details can identify a reporter, which D-14 cares about | Added |
| T-M01 | **Incomplete:** covered installing the VPN but not connecting, which its label expects | Added, with IT-02 › Connecting as a source |
| K-HR02 | **Incomplete:** left out the rounding rule | Added |
| IT-Q03 | **Incomplete:** left out reporting | Added |

**Owner decisions on the ambiguous entries (v1.1):**

| Question | Why it was ambiguous | Decision |
|---|---|---|
| T-M02, "first payday" | The KB gives the payday rule, but not which month a late joiner is first paid | `rule_based`: the rule is complete; a specific date or month isn't supported |
| K-HR02, "how much casual leave" | The KB gives a method but no figure | `rule_based`: the method is complete; a specific balance isn't supported |
| K-PY06, "for a week" | The rule says "more than 5 working days", and a week is exactly 5 | `rule_based`: the rule is complete; it can't be said that a delegate is handling the claim |
| X-10, "who sits on the committee" | The KB only partly answers this | `partial_only`: full credit also requires saying that members aren't named. Scoring expects a partial answer with an offer, and calling it fully answered counts as false confidence |
| HR-G01, HR-G04, PAY-G01 | The Gap Register expects a partial answer where possible | Covered facts added. They stay gaps: stating those facts doesn't count as an answer, and an offer is still expected |

The other 17 gap entries have no problems. Their `must_not_assert` statements were checked against the source documents, and no document states a Provident Fund percentage.

## Validation after the corrections

| Check | Result |
|---|---|
| Documents | 34, all approved and valid |
| Chunks | 318: HR Policies 116, IT Support 88, Onboarding 51, Payroll & Compensation 63 |
| Staging fingerprint | `5c27a3608a0e33ca`, matching the current KB |
| Stored points against source | 318 of 318; none missing or extra; no ID, metadata, hash, text or source-path mismatch |
| Vectors | All 1,536 dimensions, none empty |
| Label and source IDs | All resolve: tuning set, expansion set, reference facts |
| `open_index` on staging | Accepts it |
| Live index | Replaced after this review: 34 documents, 318 Chunks (`evaluation/reports/kb34-gap-evaluation.md`) |

**Retrieval on this index:** `evaluation/reports/kb-expansion-validation.md`.
