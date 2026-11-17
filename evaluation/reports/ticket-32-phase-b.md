# Ticket 32 Phase B: tuning results on the tuning set

- **Date:** 2026-11-04
- **Scope:** tune BM25 candidate selection, dense-anchored fusion and passage ordering on the 77-question tuning set, and judge the result on retrieval metrics and end-to-end answers.
- **Status:** seven of ten planned configurations are complete. Reranking stopped at about 90% on request, so its results are **indicative only**.
- **Not done in this phase:**
  - no held-out evaluation;
  - no default changes (dense is still the default);
  - no Jira writes (the harness enforces mock ticketing and a temporary ledger);
  - no commits or pushes.

## 1. Verdict

**Tuned hybrid is safe but adds no measurable answer-level benefit.** It improves retrieval on exact-term questions, but that gain doesn't reach the answers, because dense already retrieves a relevant passage for all 12 exact-term questions.

| Acceptance criterion | Tuned hybrid vs dense | Result |
|---|---|---|
| No material answer-quality regression | 1 question worse by majority label (X-06), caused by the classifier before retrieval; allowed: noise floor 1 + 1 = 2 | **Met** |
| Stable gap escalation | 15/36 runs vs 14–16/36 across three dense runs | **Met** (no change, but the baseline itself is low; see §5) |
| Stable citation accuracy | Document level 0.966 vs 0.961–0.966; chunk level 0.855 vs 0.859–0.870 | **Met at document level**; chunk level is 0.004 below the lowest dense run, less than the 0.011 spread between dense runs |
| Acceptable latency | Median 3.33 s vs 3.34–3.38 s in the same batch (limit: +0.3 s) | **Met** |
| Measurable benefit on exact-term queries | Retrieval: yes (one question at hit@1). Answers: no | **Partly met** |

**Recommendation:** keep dense as the default. Tuned hybrid is the right no-rerank candidate for the held-out test, but on this evidence it should not be adopted. See §10.

## 2. What was tuned

| Setting | Value | Evidence |
|---|---|---|
| BM25 query | Identifier terms only; questions without one get the exact dense result | Close call: with no answerable regression, both reach exact-term hit@1 of 0.83, with MRR 0.896 (identifiers) vs 0.892 (full query). Identifiers also leave more questions untouched |
| Identifier rarity (`MAX_IDENTIFIER_CHUNKS`) | 5 | 3 and 5 tie. 8 is riskier (answerable hit@1 as low as 0.78 at higher weights), and 12 never reaches the best exact-term score without an answerable regression |
| Keyword weight | 0.5 against dense's 1.0 | The only tested weight with no regression at the best exact-term score; 1.0 and above demote X-05 and HR-Q11 |
| RRF constant | 60 | 10, 30 and 60 gave the same results at the chosen settings, so this is not a sensitive choice |
| Fusion depth | 20 | 10 and 20 gave the same results at the best settings |
| Keyword cosine margin (new) | 0.10 | Same metrics as no margin, with fewer passages changed (X-02 and HR-Q11 no longer move) |
| Passage order | Cosine (`@rank` tested) | `@rank` gave no reliable answer gain |

The two offline sweeps covered 576 combinations each, used real embeddings, and made no chat calls. They used the global search scope and a single phrasing of each question.

**Pre-existing values:** the identifier gate, weight 0.5 and `@rank` option were already in the uncommitted code when Phase B was approved. The sweep confirmed those values, and the margin is the only new retrieval setting. `eval_retrieval` gained recall@k, and `eval_answers` gained `changes_from_baseline`. The earlier `phaseB-tuned` retrieval file is superseded: it appears to have scored ranks in cosine order, because even its reranked hit@1 equals dense's.

## 3. Retrieval results (global scope)

| Config | Answerable hit@1 | Answerable MRR@5 | Answerable recall@5 | Exact-term hit@1 | Exact-term MRR@5 | Exact-term recall@5 | Gate pass, gaps |
|---|---:|---:|---:|---:|---:|---:|---:|
| Dense | 0.88 | 0.926 | 0.990 | 0.75 | 0.829 | 0.958 | 0.83 |
| Untuned hybrid | 0.80 | 0.874 | not measured | 0.67 | 0.812 | not measured | not measured |
| Tuned hybrid | 0.88 | 0.932 | 0.990 | 0.83 | 0.896 | 1.000 | 0.83 |

- hit@5 is 1.00 for dense on both groups, so hybrid can only improve order, or add a second relevant passage.
- The gain comes from three questions:
  - **X-11:** rank 4 to 1, and adds the second relevant passage;
  - **X-03:** rank 5 to 4;
  - **HR-Q05:** rank 5 to 2.
- One question is 0.083 of exact-term hit@1 (n = 12), so that gain is a single question.
- Gate pass is the same in both modes, and the failing questions (X-12, HR-G06, IT-G01) have the same best cosine.

## 4. End-to-end results (77 questions × 3 repeats = 231 runs per configuration)

Live `gpt-4o-mini`, real index. There were no error runs and no fallback-model use.

| Config | Batch | Answer questions: supported runs | Majority supported (of 65) | Exact-term runs (of 36) | Gap escalated runs (of 36) | Gap answered wrongly | Gap clarified, no offer | Misrouted runs | Citation precision, doc / chunk | Unstable questions | Latency median / p95 (s) | Cost / run |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Dense | 1 | 174/195 | 59 | 25 | 16 | 2 | 18 | 17 | 0.961 / 0.859 | 4 | 3.34 / 4.83 | $0.00059 |
| Dense#2 | 1 | 174/195 | 59 | 26 | 16 | 1 | 19 | 16 | 0.964 / 0.860 | 7 | 3.38 / 4.89 | $0.00060 |
| Dense#3 | 2 | 171/195 | 59 | 25 | 14 | 2 | 20 | 19 | 0.966 / 0.870 | 8 | 3.59 / 5.07 | $0.00059 |
| **Tuned hybrid** | 1 | **174/195** | **58** | **24** | **15** | **3** | **18** | **17** | **0.966 / 0.855** | **4** | **3.33 / 4.52** | **$0.00060** |
| Tuned, no margin | 1 | 174/195 | 59 | 25 | 16 | 3 | 17 | 17 | 0.966 / 0.862 | 4 | 3.39 / 4.74 | $0.00059 |
| Tuned `@rank` | 2 | 173/195 | 57 | 24 | 15 | 1 | 20 | 18 | 0.960 / 0.853 | 7 | 3.54 / 5.43 | $0.00059 |
| Untuned hybrid | 2 | 178/195 | 59 | 30 | **9** | 3 | **23** | 18 | **0.940 / 0.842** | 3 | 3.60 / 5.13 | $0.00059 |

Citation precision is measured over answer runs that cite something.

**Noise floor:** the three dense runs differ from each other on one majority label per pair (always PAY-C02). Unstable questions range from 4 to 8.

**How far tuned hybrid changes what the model sees:** compared with all nine dense runs, only X-03 and X-11 had a different passage set in every run. IT-Q13 and ON-Q04 differed in one run each, which follows from a varying search rewrite. Everything else was the same passage set as some dense run, so differences on those questions can't come from fusion.

**Untuned hybrid is rejected.** It has the best exact-term count, mainly because X-11 is answered in all 3 runs, and the most supported runs. But it changes the passages on 56 questions, has the lowest gap escalation (9/36), and has the lowest citation precision. HR-G04 and HR-G05 lose their Escalation Offers, mixed-question recall drops to 0.857, and one answerable run misses every relevant passage.

## 5. Per-question changes

### Tuned hybrid vs dense

Counts are successes out of 3 in dense / dense#2 / dense#3 → tuned.

| Question | Counts | Cause | Attributable to hybrid? |
|---|---:|---|---|
| X-06 "Where is PeopleHub Equity?" | 2 / 3 / 2 → **0** | Classifier said out of scope; this happens before retrieval | No |
| PAY-Q08 "Do I still need Form 12BB?" | 3 / 2 / 2 → 2 | Occasional "no information" with the same top passage | No, also in dense |
| HR-G02 sick days + encashment (gap) | 3 / 3 / 2 → 2 | One full answer on a mixed gap | No, also in dense#3 |
| T-M02 laptop + payday | 2 / 2 / 2 → **3** | Classifier "unclear" didn't occur this time | No |
| X-10 "Who sits on the Internal Committee?" | 2 / 2 / 2 → **3** | Passages match dense; model variability | No |
| IT-Q14 phishing click | 0 / 1 / 0 → 1 | Classifier safety label | No |
| PAY-C02 PF percentage (gap) | 1 / 2 / 0 → 1 | Tracked separately (§7) | No |
| X-03 "extension 2911" | 3 / 3 / 3 → 3 | Passages changed; label unchanged | Yes, with no label effect |
| X-11 "extension 2040" | 0 / 0 / 0 → 0 | Second relevant passage now retrieved, yet still a clarifying question | Yes, with no label effect |

**No per-question change in a majority label can be attributed to the tuned hybrid's retrieval.**

### Other configurations vs dense (majority labels)

- **Tuned, no margin:** none worse, none better.
- **Tuned `@rank`:**
  - Worse: X-06 (classifier) and X-10 (passages same as dense, so model noise).
  - Better: PAY-C02, which is within noise.
  - X-11 was supported in 1 of 3 runs, the only sign of a real ordering effect. It gets a relevant passage first, so a larger sample might show a benefit.
- **Untuned:**
  - Worse: T-M02 (classifier), HR-G04 and HR-G05 (lost offers, 0/3).
  - Better: X-11 (3/3).

### Pre-existing gap finding: a low baseline in every configuration

Only **14–16 of 36 gap runs** reach an Escalation Offer under dense. **Six gaps get a first-turn clarifying question instead, in all nine dense runs:** HR-G01, HR-G03, HR-G07, IT-G02, IT-G03, PAY-G01. Four of them get the generic "I'm not sure what you're asking about" reply.

- The Phase A pilot's 5 of 6 escalated was misleading, because it sampled three gaps.
- These replies aren't false answers. A later turn may still reach an offer, which this first-message harness can't see.
- It does need reviewing against AC-B1, and is a likely source of unnecessary friction. It has nothing to do with retrieval mode, because it's the same under every configuration.

## 6. Latency and cost

| Comparison (same batch, same load) | Median | p95 |
|---|---:|---:|
| Batch 1: dense → tuned hybrid | 3.34 → 3.33 s | 4.83 → 4.52 s |
| Batch 1: dense#2 → tuned hybrid | 3.38 → 3.33 s | 4.89 → 4.52 s |
| Batch 2: dense#3 → tuned `@rank` | 3.59 → 3.54 s | 5.07 → 5.43 s |
| Batch 2: dense#3 → untuned | 3.59 → 3.60 s | 5.07 → 5.13 s |

- Search alone takes about 2 ms more on identifier questions (exact-term median 1.8 → 3.5 ms), and the same on others. That run overlapped with batch 1, so it's a rough figure.
- Compare only within a batch. Configurations ran in parallel (four, then six), so these aren't absolute latencies.
- **Usage:** the seven complete configurations recorded 6,201 API calls, 5.36M input and 260K output tokens, about $0.96 at the assumed prices. The three partial configurations add an estimated 2,900 calls and $0.50, and they are estimates because their token records were lost.

## 7. Tracked separately (not fixed in ticket 32)

**PF over-answering (PAY-C02):** answered as if covered in 2 / 1 / 1 runs of 3 under dense, dense#2 and dense#3, and 2 under tuned, 3 under no margin, 1 under `@rank`, 3 under untuned. This varies in every configuration, including dense, so it's an Answer Coverage issue.

**Classifier: stable errors in every configuration, about 7% of runs:**

| Question | Classifier label | Note |
|---|---|---|
| IT-Q08 "VPN says authentication failed" | ticket request | Misroute (corrected on review; see the gap and routing analysis) |
| IT-Q14 "clicked a phishing link" | safety emergency (usually) | Misroute (corrected on review; see the gap and routing analysis) |
| ON-Q08 "When will my email account work?" | status check | Misroute |
| X-09 "ThinkPad or MacBook?" | out of scope | Misroute |
| X-12 "What is Tele-MANAS?" | out of scope | Misroute of a Knowledge Base term; its cosine is also 0.34, just under the 0.35 gate |

**Classifier: unstable questions:**
- T-M02 ("unclear", about 1 in 3 runs);
- X-06 (out of scope, 0–3 of 3 runs);
- IT-Q05, ON-Q06 and IT-G01 occasionally.

X-06 alone produces tuned hybrid's only majority regression, so classifier noise currently outweighs the retrieval effect being measured.

## 8. Reranking: indicative only, incomplete evidence

**Limits of this evidence:**
- All three configurations were stopped in repeat 3 (207, 209 and 203 of 231 runs).
- Only labels survive, in `eval-runs/phase-b-preserved/logs-final/`. There are no citation, passage, token or latency records.
- The table below uses repeats 1–2 only, and 2 repeats per question can't separate most effects from noise.
- **Nothing here is an acceptance result**, and no reranking configuration should go to the held-out test on this data alone.

| Config (repeats 1–2) | Supported (of 130) | Exact-term (of 24) | Gaps escalated (of 24) | Gap answered wrongly |
|---|---:|---:|---:|---:|
| Dense / dense#2 / dense#3 | 115 / 116 / 112 | 16 / 17 / 16 | 11 / 10 / 10 | 1 / 1 / 1 |
| Tuned hybrid | 116 | 16 | 11 | 1 |
| Dense + rerank | 114 | 16 | 12 | 1 |
| Tuned + rerank | 115 | 17 | 12 | 2 |
| Tuned + rerank `@rank` | 120 | 20 | 12 | 2 |

- Tuned + rerank `@rank` is the only configuration that hints at an answer-level gain. X-10 and X-11 improve, but so do X-06 and T-M02, which are classifier noise.
- **Retrieval only, older runs:** before the Phase B tuning, reranking gave answerable hit@1 of 0.96–0.98 and exact-term 0.92–1.00, the largest ranking gains seen. Those predate the margin and the identifier gate as tuned.
- **Latency, also rough:** about +0.95 s per search in the earlier retrieval-only runs; about +0.9 s per turn from the partial batch's throughput (about 4.4 vs 3.5 s per run). The planned separate measurement was not run, to avoid further API use.
- **Cost:** about 30–50% more per run in the pilot.

## 9. Limitations

- **Tuning-set results are optimistic.** The settings were chosen on these questions, and the exact-term gain rests on a single question.
- **`supported` is a proxy.** It checks coverage and cited documents, not whether the facts are right. No answer was fact-checked.
- **One annotator** wrote all labels and questions, and the exact-term set was written knowing BM25 favours identifiers.
- **First-message only.** Follow-up turns, such as a clarification leading to an offer, aren't measured.
- **Three repeats** can't resolve small effects: dense's own runs vary from 171 to 174 supported.
- **The untuned baseline was recreated** in-process, without repo changes. It matches Phase A's recorded retrieval (hit@1 0.80, MRR 0.874 vs 0.873) but isn't the original code.
- **Margin isn't justified by answers.** With and without it, the results can't be told apart; it's kept as a safeguard because it changes fewer passages.
- **Held-out integrity:**
  - An early test run in Phase B included a guard test that parses the held-out file and asserts question counts. Nothing was displayed, and no tuning used it.
  - That test and the freeze test were then left out, so the SHA-256 wasn't re-verified. The file's modified time (13:00) and size are unchanged from before tuning. Run `tests/test_evaluation_sets.py` before Phase C.
- **Tests:** after the code changes, the hybrid and harness tests passed (43, excluding the held-out loader). The full suite wasn't run.
- **Other documents:** ticket 32 and ADR-0007 still describe the pre-Phase-B results, and should be updated after this review.

## 10. Recommendation for Phase C

Keep dense as the default for now. Proceed only after these steps:

1. **Add checkpoint and resume to the harness** (§11), which is cheap insurance for a one-time test.
2. **Decide whether reranking is a candidate.** If so, first rerun tuned + rerank `@rank` on the tuning set (about $0.18 and 14 minutes), then run it with the separate latency measurement.
3. **Fix the acceptance rule before opening the set, and define the benefit criterion.** Suggested:
   - exact-term retrieval benefit (MRR above dense);
   - no answer-level regression beyond the noise floor + 1;
   - adoption as default requires an answer-level benefit, otherwise hybrid stays available but off.
4. **Choose the configurations.** Suggested: dense, dense#2 and tuned hybrid (cosine order), 60 questions × 5 repeats. That's 900 runs, about $0.55 and about 55 minutes if sequential, which also gives clean latency.
5. **Verify the freeze** by running `tests/test_evaluation_sets.py`, then start.

**Expected outcome:** given these results, tuned hybrid will most likely be confirmed as safe but without an answer-level benefit. Phase C is still useful because it's cheap, tests the retrieval gain on unseen exact-term questions, and gives the ticket a defensible final decision. The set can only be used blind once, so if a retrieval-mode decision isn't needed soon, it's reasonable to fix the gap-escalation and classifier issues first, since they currently swamp the effect being measured.

## 11. Checkpoint and resume (proposal; since approved and built)

Built after review as proposed, except that one `runs.jsonl` holds all configurations, and retry-eligible `error` runs are replaced by their retry. See `eval_answers`' docstring and `tests/test_eval_checkpoints.py`.

The loss happened because `eval_answers` keeps every run in memory and writes its results file only when all configurations finish. The proposal:

| Part | Design |
|---|---|
| **Checkpoint** | Append each `Run` as one line to `eval-runs/<run-id>/<config>.jsonl`, flushed after each run. A stop loses at most the run in flight. |
| **Manifest** | `manifest.json`, written first: set path and SHA-256, KB fingerprint, models, top k and min score, the hybrid constants, repeats, and the git commit with a dirty flag. |
| **Resume** | `--resume <run-id>` loads the JSONL and skips each completed `(config, repeat, case_id)`. It re-runs `error` runs and ignores a torn last line. It **refuses to continue if the manifest doesn't match**, so a run can't mix code or data versions. |
| **Graceful stop** | The harness checks for a `STOP` file in the run folder between runs (and handles Ctrl-C), finishes the current run, and exits with a resume hint. A file works across processes on Windows, where sending signals is unreliable. |
| **Summary** | Always derived from the JSONL, written to a temporary file and then renamed. `--summarise <run-id>` rebuilds it with no API calls, including from a partial run, and marks the result partial. |
| **Spend limit (optional)** | `--max-cost` keeps a running estimated cost and stops gracefully at the limit. |

**Size:** about 60–80 lines in `eval_answers.py`, with no retrieval or application changes, plus offline tests for resume-skip, torn lines, manifest mismatch, the stop file and summaries of partial runs.

**Caveat:** a resumed run spans two time windows, so its latency is less comparable. The summary should flag that, and Phase C should use a separate timing-clean run if latency is decisive.

## 12. Files

- **Complete results:** `eval-runs/answers-*-b1-*.json`, `answers-*-b2-*.json` (`b1-dense`, `b1-dense2`, `b2-dense3`, `b1-hybrid-margin`, `b1-hybrid-nomargin`, `b2-hybrid-rank`, `b2-untuned`)
- **Retrieval:** `eval-runs/retrieval-20261104T214818Z-phaseB-margin.json`
- **Logs, scripts and analysis:** `eval-runs/phase-b-preserved/`

`eval-runs/` is git-ignored, so these stay on this machine unless copied.
