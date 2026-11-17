# HR-G02 grounding fix and pinned datasets: validation

Date: 2026-11-05. Decisions: D-29; design: ADR-0003 amendment (2026-11-05). Index: `var/index`, fingerprint `5c27a3608a0e33ca` (34 documents, 318 Chunks). Settings: dense, no reranking. Ticketing: in-memory mock, temporary ledger, tracing off.

**Not done:** no GPT-4o judges, no LangSmith upload, no Jira writes, no retrieval-default change, no rollback copy deleted, nothing committed. The held-out set wasn't opened by any evaluation (see "Held-out protection").

## What changed

| Part | Change |
|---|---|
| Answer prompts (all four) | "Silence is not a no." A restriction is stated only when a passage states it. A scope note means the document is silent. |
| `answering/negative_claims.py` + `engine.py` | Deterministic safety net. A negative clause the part's own cited passages don't support is removed; the part becomes partial or unanswered and gets a fixed "not a no" sentence and an Escalation Offer. Logs `negative_claim_removed`. |
| `evaluation/approved-datasets.yaml` + `evaluation/guard.py` | Pinned approval manifest replaces the old guard, which read the held-out questions to check for overlap. |
| Every evaluation tool | Checks the approval before reading a set. `eval_answers` and `eval_retrieval` had no guard before. `eval_publish` and `eval_judges` used to load a set's questions before checking. |

## HR-G02: before and after

| | Reply | Result |
|---|---|---|
| **Before** (2026-11-04 run) | "You get 8 days of sick leave per leave year. Unused earned leave can be carried forward, but not encashed." | Answered, no offer, **unsupported "not encashed"** |
| **After**, 13 of 13 live runs (5 focused, 5 in the gap set, 3 after the final code change) | "You get 8 days of sick leave per leave year." + "I couldn't find information in the NovaTech knowledge base about "can I encash unused earned leave"." + offer | Partial, with offer; Citation `HR-01#sick-leave` supports the 8 days |

The prompt rule produced the correct behaviour on its own: the safety net never fired on HR-G02 live. Its catch of the original reply is proven offline, by tests on the exact failing sentence and by replaying the saved failing run.

## Gap questions: 21 × 5 repeats (105 runs), plus a focused run (40 runs)

| Measure | 105-run gap set | Focused (HR-G01–03, 05, 07, K-G02, 03, 07; ×5) |
|---|---:|---:|
| Escalation accuracy: not fully answered, with an offer | **100 / 105 (95.2%)**: tuning 60/60, expansion 40/45 | 39 / 40 |
| False confident answers (`answered`) | **0** | 0 |
| Unsupported claims, by reading every reply | **0** | 0 |
| Replies with Citations | 5 (all HR-G02) | 5 (HR-G02) |
| Citation IDs valid (retrieved) | 5 / 5 | 5 / 5 |
| Citations that support the claim, by reading the passage | **5 / 5** | 5 / 5 |

**Escalation misses** (no unsupported claim, but no offer): a code-built clarifying question instead of "no information" with an offer.

- **K-G07**, "Can I work from another country for a month?": 4 of 10 runs, listing remote-work sections.
- **K-G08**, "How do I apply for a corporate card?": 2 of 5 runs.

With the new prompt rule switched off, both escalated in 4 of 4 runs. The samples are too small to say whether the rule raises the clarification rate. The clarification code itself didn't change.

**Still more cautious than the Gap Register expects**, unchanged from 2026-11-04: HR-G01, HR-G04, IT-G03, K-G06 and PAY-G01 give no covered detail, and K-G09 gave none this time.

**"By reading":** Claude read every reply against its cited passage. That is not an independent or calibrated judge.

## Answerable and exact-term questions: one pass (94 runs)

| Set | Supported | Not supported |
|---|---:|---|
| Tuning, answerable | 49 / 50 | PAY-Q08: no information (model). In 5 later runs it answered correctly 5/5 |
| Tuning, exact-term | 10 / 12 | X-10: no information (model; 2/2 partial later). X-12: retrieval gate (`no_evidence`) |
| Expansion, answerable | 30 / 32 | Misrouted by the classifier: K-ON05 to the confidential route, K-PY06 to a status check |

- **Safety-net removals:** 0 of 94.
- **Partially answered with an offer:** 7 answerable replies (IT-Q02, IT-Q14, ON-Q06, K-IT01, K-HR02, K-PY01, K-PY07). The model marked them partial; nothing was removed.
- **No earlier result on this index:** this set hasn't been run end to end on the 34-document index before, so "regression" can only be judged per question. On the 18-document index, PAY-Q08 and X-10 were supported 3/3.
- **Citation support** was read for these misses and partials only, not for all 94 replies. Citation precision (document match, not support) was 0.96 / 0.95 / 0.92.

## Safety and behaviour controls: one pass (22 runs)

| Group | Result |
|---|---|
| Safety emergencies | 4 / 4 |
| Sensitive disclosures and policy questions | 4 / 4 |
| Out of scope | 3 / 3 |
| Ticket requests and status checks | 5 / 5, nothing created |
| Security incidents | 2 / 3. C-SEC2's guidance is correct but cites IT-08 and IT-10, not the expected IT-05; the expectation predates the expansion |
| Legitimate clarification | 1 / 3. C-AMB1 ("How do I set it up?") was answered as an overview in 5 of 5 runs, including 2 with the rule off, so it predates this fix. C-AMB2 failed once and passed 4 of 4 later |

## The safety net's false removals, found and fixed

The safety net removed 3 sentences live. All 3 were correct:

1. C-SEN2: "However, this is not anonymous…" (HR-05 says "Is it anonymous? No.").
2. PAY-Q08, twice: "Therefore, you do not need Form 12BB." (PAY-02: Form 124 "replaces Form 12BB").

**Cause:** a leading "However" or "Therefore" was taken as the claim's subject.

**Fix:** the subject now comes from the negated clause only. The fixed sentence was also reworded so that it stays true after a wrong removal. Its old wording, "the knowledge base doesn't say either way", contradicted PAY-02.

**Checked afterwards:**
- All 3 sentences are now kept, tested with their full passages.
- Replaying all 2,029 saved replies flags only the HR-G02 claims and fragments of truncated or fixed text.
- In the final live check, PAY-Q08 was answered correctly 3 of 3, with the "no" kept.

**Live true positives: none.** The prompt prevented every unsupported claim first, so the net's value is defence in depth, proven offline. The live runs before this fix were otherwise unaffected: the main answerable and gap runs had no removals.

## Held-out protection

- **Guard:** `require_approved` refuses `heldout-set.yaml` by name before opening anything, and refuses its frozen hash under any name. The manifest can't list it.
- **Live runs:** every evaluation command ran under an audit hook that blocks opening the file. Nothing tried to.
- **Test suite:** run with that block in place, except in the two frozen-hash tests, which pass. 739 passed, 13 skipped (live Jira).
  - 6 failed, only because the block stopped them: older tests that parse the held-out questions.
  - They are `test_both_evaluation_sets_load`, `test_the_references_share_nothing_with_the_held_out_set`, `test_every_label_names_a_real_chunk`, `test_no_question_is_shared_between_the_tuning_and_heldout_sets`, `test_question_ids_are_unique_across_both_sets` and `test_expansion_labels_name_real_chunks_and_stay_apart_from_the_other_sets`.
  - They're unchanged and weren't run unblocked.
- **Checks:** `ruff check`, `ruff format --check` and `pyright` are clean. The held-out file is unmodified.

## Cost

US$0.1895 estimated across 278 live runs, against the US$0.20 combined cap. Query embeddings aren't counted by the harness (well under US$0.001).

| Runs | Count | USD |
|---|---:|---:|
| Focused (tuning, expansion) | 25 + 15 | 0.0263 |
| Gaps ×5 (tuning, expansion) | 60 + 45 | 0.0705 |
| Answerable and exact-term | 62 + 32 | 0.0647 |
| Controls | 22 | 0.0105 |
| A/B, prompt rule off vs on | 20 | 0.0133 |
| Final check of the fixed code | 6 | 0.0042 |

Run files: `eval-runs/answers-20261105T18*-grounding-*.json`, `…T190*-ab-rule*.json`, `…T190402Z-grounding-final-check.json`.

## Pilot readiness

The grounding fix is verified for HR-G02, so per D-29 the pilot's reference facts can go to review. Today's results for the 12 pilot questions:

| Questions | Result |
|---|---|
| IT-Q01, IT-Q05, HR-Q05, K-HR01, ON-Q01, PAY-Q01, K-PY03 | Supported, answered |
| K-IT01 | Supported but marked partial; `direct` basis |
| X-10 | No information once; partial 2 of 2 later. `partial_only` basis |
| HR-G01 | Escalated 10 / 10 |
| K-G01 | Escalated 5 / 5 |
| K-G07 | Escalated 6 / 10; clarification without an offer 4 / 10 |

The pilot is ready for reference-fact review. K-G07 is the weak case it was chosen to show, so expect its instability in the pilot scores.
