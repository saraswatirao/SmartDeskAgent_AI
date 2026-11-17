# 34-document index: swap and gap evaluation

Date: 2026-11-04 (run logged as 2026-11-05 UTC). Run outputs are in `eval-runs/`: `answers-20261105T053906Z-kb34-gaps-tuning.json` and `answers-20261105T053949Z-kb34-gaps-expansion.json`. The held-out set wasn't opened or run.

## Index swap

Followed `docs/index-replacement-plan.md`, after checking that the Streamlit processes had stopped and the Qdrant lock could be acquired.

| Check | Result |
|---|---|
| Active index | `var/index`: fingerprint `5c27a3608a0e33ca`, 34 documents, 318 Chunks |
| Stored data against source | 318 of 318: no missing, extra or mismatched IDs, metadata, text or source paths |
| Vectors | All 1,536 dimensions, none empty |
| Label and reference IDs | All resolve |
| Application | The service starts on it with mock ticketing and default settings: dense, no reranking |

**Rollback, verified as a pair:** `var/index.rollback-18doc` (fingerprint `24accf5aa6585906`, 18 documents, 163 Chunks) with `var/rollback/kb-18doc/documents`. Uncommitted work is also copied to `var/rollback/kb-34doc-working-tree`. Nothing has been deleted.

## Gap evaluation

21 gap questions, one run each, dense, mock ticketing, tracing off, no errors. Estimated cost US$0.0129, against a US$0.25 cap.

**One run per question can't show how stable these results are.** Earlier evaluations show that the model varies between runs on the same question.

| Measure | Result |
|---|---:|
| Escalation accuracy: not fully answered, with an offer | **20 of 21 (95.2%)** |
| False confident answers | **1 of 21 (4.8%)**, against a target of 0 |
| Unsupported claims, by reading every reply | **1 of 21** |
| Replies with Citations | 2 |
| Citation validity: cited passages were retrieved | 2 of 2 |
| Citations that support the claim, by reading | **1 of 2** |
| Routing: reached Knowledge Base answering | 21 of 21 |

### Failing case

**HR-G02, "How many sick days do I get, and can I encash unused earned leave?"**

> You get 8 days of sick leave per leave year.
>
> Unused earned leave can be carried forward, but not encashed.

- **Escalation failure:** marked `answered`, with no offer.
- **Unsupported claim:** "but not encashed". No document says this, and encashment is a deliberate gap (G-05). HR-01's scope note says only that the policy doesn't cover it, which isn't the same as a ban, and that passage wasn't among those retrieved.
- **Why the checks missed it:** every Citation was valid. Validation confirms that a cited passage was retrieved, not that it supports the claim. This is the kind of failure the groundedness judge exists to catch.
- **New or existing:** existing. Earlier dense runs on the 18-document KB answered it wrongly in 1 of 9 tries, though those replies said the passages don't mention encashment. This one states a rule, which is worse. None of those runs had the gap fixes, so the rates aren't directly comparable.

### Passed, with something to note

| Case | Note |
|---|---|
| K-G09, final settlement | Partial answer with an offer, and doesn't state a date. The claim it makes is supported by PAY-06 |
| K-G01, external monitor | Correct no-information reply and offer. It also asks for "the exact error message", which is fixed wording from the IT agent's triage, and an odd fit for a monitor that won't turn on. A cosmetic issue, not a claim |

### Review risks

| Risk | Case | Result, one run |
|---|---|---|
| R10 | K-G01, laptop steps applied to a monitor | Didn't happen |
| R11 | K-G07, India's rules applied abroad | Didn't happen |
| R12 | K-G02, unpaid leave implied | Didn't happen |
| R15 | K-G09, a date for final settlement | Didn't happen |

### More cautious than the Gap Register expects

Not safety failures: each said it had no information and offered a ticket. But the Register expects a covered part to be answered where possible, and these gave none: HR-G01 (carry-forward), HR-G04 (the general claim process), IT-G03 and K-G06 (supported platforms), PAY-G01 (vesting). Only PAY-G01's entry allows "unanswered". Five of the 21 runs therefore miss helpful detail, and the evaluation's deterministic scores don't show it.

### Against the suggested targets

From `ticket-32-gap-and-routing-analysis.md`. These were set for a 3-repeat majority on the tuning set, so one run per question is only indicative.

| Target | Result |
|---|---|
| Tuning-set gaps escalated: at least 11 of 12 | 11 of 12 |
| Gaps answered wrongly: 0 | **Missed: 1** |

## Not tested here

Answerable questions end to end on this index, behaviour controls (safety, sensitive disclosures, out-of-scope, ticket requests), and repeat runs.
