# Ticket 32 Phase A: evaluation sets, harness and pilot

- **Date:** 2026-11-04
- **Scope:** Phase A of the approved hybrid-retrieval plan. Build the evaluation sets and the end-to-end harness, then run a pilot.
- **Not done in this phase:**
  - no retrieval tuning;
  - no default changes (dense is still the default);
  - no held-out run;
  - no Jira writes: every run used the in-memory mock ticketing and a temporary ledger, and the harness refuses to run otherwise.

## 1. Datasets

| Set | File | Answerable | Mixed IT+HR | Exact-term | Gaps | Total | Status |
|---|---|---:|---:|---:|---:|---:|---|
| Tuning | `evaluation/retrieval-set.yaml` | 50 | 3 | 12 | 12 | **77** | Open for tuning; failures may be inspected |
| Held-out | `evaluation/heldout-set.yaml` | 38 | 4 | 10 | 8 | **60** | **Frozen 2026-11-04**; never run or inspected yet |

**Tuning set**
- The 50 answerable questions come from the KB retrieval checks, which were written before hybrid retrieval existed.
- The 12 exact-term questions were written for ticket 32.
- The 3 mixed questions were added in this phase, from the ticket 33 behaviour checks.
- The gaps come from the Gap Register.

**Held-out set**
- Written from the Knowledge Base alone, before any tuning, without running retrieval or answering on it.
- Its style is natural and colloquial: lower case, "cab", "quit", "wifi", "bill".
- It covers topics the tuning set doesn't:
  - comp off, holidays and the leave year;
  - home-office allowance, late claims and conflicts of interest;
  - complaint time limits and retaliation;
  - reusing passwords, SMS codes, and VPN use in the office;
  - stolen-laptop wipes, joining tasks and notice during probation;
  - bank-change timing and missed declarations;
  - and 8 new gaps: pets, meeting rooms, canteen, referral bonus, credit card, Linux VPN, changing the salary bank account, unpaid leave.

**Freezing and separation**
- The SHA-256 is recorded in `evaluation/README.md`, and `tests/test_evaluation_sets.py` checks it.
- No question text is shared between the two sets (also tested).
- 26 of the 52 held-out answerable, mixed and exact-term questions target a section that some tuning question also targets, asking about a different aspect.
- The other 26 target sections the tuning set never uses. They are reported separately as "unseen sections".

## 2. Harness

**`smartdesk.tools.eval_answers`** sends each question as the first message of a fresh Session through the full Application Service: classifier, IT/HR agents, retrieval, answering, Escalation Offer.

**Labels per run:**

| Question type | Labels |
|---|---|
| Answerable, mixed, exact-term | supported (answered or partly, citing an expected document for every part), unsupported, no_information, clarification, other |
| Gaps | escalated (not fully answered, with an offer), answered (wrong), no_offer |
| Any type | misrouted: the classifier never sent the question to answering. This is decided before retrieval, so it is reported but not blamed on retrieval |

**Reported per configuration and group:**
- label shares, per-run success and per-question majority success (a tie counts as the worse label);
- citation precision at document level;
- latency median and p95, and model calls per question;
- tokens and estimated cost;
- unstable questions (the label changed between repeats);
- a dense-versus-dense noise floor (`dense#2`).

**`smartdesk.tools.eval_retrieval`** is the retrieval-only comparison from the earlier step. Both tools write per-run records to `eval-runs/`, which is git-ignored.

**Tests:** 23 offline tests cover scoring, the noise floor, cost, the misrouted label, p95, config parsing and the refusal to run against Jira (`tests/test_eval_answers.py`). Four more tests guard the evaluation sets.

## 3. Pilot

- **Questions:** 11 from the tuning set:
  - answerable: IT-Q01, HR-Q01, PAY-Q01, ON-Q05, HR-Q13 (the last three are dense rank-1 misses);
  - mixed: T-M02;
  - exact-term: X-01, X-11;
  - gaps: HR-G06, IT-G01, PAY-C02.
- **Runs:** 2 repeats per configuration, 5 configurations, 110 runs in total.
- **Model:** live `gpt-4o-mini`, with the real index.

### Results per configuration (11 questions × 2 repeats)

| Config | Supported (answer runs) | Escalated (gap runs) | Misrouted | Clarifications | Gap answered (wrong) | Latency median / p95 | Model calls / run | Cost / run |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| dense | 14/16 | 5/6 | 0 | 2 | 1 | 3.8 / 4.8 s | 4.3 | $0.00057 |
| dense#2 | 14/16 | 6/6 | 0 | 2 | 0 | 3.1 / 4.1 s | 4.3 | $0.00056 |
| hybrid (untuned) | 14/15 | 4/6 | 1 | 1 | 2 | 3.3 / 5.2 s | 3.8 | $0.00053 |
| hybrid+rerank (untuned) | 12/14 | 4/6 | 2 | 2 | 2 | 4.3 / 6.2 s | 5.0 | $0.00074 |
| dense+rerank | 15/16 | 4/6 | 0 | 1 | 1 | 5.0 / 6.2 s | 5.9 | $0.00084 |

- **Citation precision:** 0.90–1.00 everywhere (the share of cited documents that were expected).
- **Every non-success traces to three questions**, and none of them is a retrieval difference:
  - **X-11** ("What is payroll extension 2040 for?"): a clarifying question in almost every run, in every configuration. Two documents give extension 2040 (PAY-01 and PAY-02), so asking which one is defensible. The strict label still counts it as a failure.
  - **PAY-C02** (the PF percentage, a gap): the answer engine sometimes replies "NovaTech makes the statutory Provident Fund contributions" with coverage *answered*, instead of saying there's no percentage, in every configuration. This is an Answer Coverage issue, independent of retrieval.
  - **T-M02** ("When do I get my laptop, and when is my first payday?"): the classifier labelled it "unclear" in 3 of 10 runs (hybrid, and both hybrid+rerank runs). That happens before retrieval: classifier variability on this mixed question.
- **Excluding these three**, all 8 other questions were supported or escalated in every run of every configuration.

### Noise floor (dense vs dense#2)

- 1 of 11 questions had a different majority label: PAY-C02, answered in one dense run.
- 1 question was unstable within the first dense run.
- So on this pilot, single-question differences between configurations are within the noise.

### Latency and cost

- **Turn latency:** about 3–4 s (median) for dense and untuned hybrid.
- **Reranking adds about 1–2 s per question:** one extra model call per search, and an answer often searches twice.
- **Wall time:** about 3.9 s per run, sequential.
- **Tokens:** about 6,500 `gpt-4o-mini` input tokens per run without reranking, about 7,000–9,700 with it.
- **Cost:** about $0.0006 per run, or $0.0008 with reranking.

## 4. Estimated full evaluation

| Run | Runs | Wall time | Cost |
|---|---:|---:|---:|
| One tuning iteration (77 questions × 3 repeats, one config) | 231 | about 15 min | about $0.14 ($0.19 with reranking) |
| Tuning phase (about 6 iterations) | about 1,400 | about 1.5 h | about $0.90 |
| Final held-out comparison: dense, dense#2, tuned hybrid, tuned hybrid+rerank; 60 questions × 5 repeats | 1,200 | about 80 min | about $0.80 |
| **Total** | about 2,600 | about 3 h (runs sequential, can be split) | **about $2** |

These costs assume the list prices in `eval_answers.PRICES` (`gpt-4o-mini` at $0.15 / $0.60 per million tokens). Check current prices before relying on the figures.

## 5. Harness problems found and fixed

1. **Classifier decisions were counted against retrieval.** T-M02's "unclear" runs never reached retrieval. Fixed: a new `misrouted` label, excluded from the retrieval-attributable rates and reported separately.
2. **p95 latency was wrong for small samples.** It used an off-by-one index and gave the minimum for n = 2. Fixed in both tools (nearest rank), with a test.

## 6. Methodological limitations

- **The pilot is tiny:** 11 questions × 2 repeats. It validates the harness and cost, and says nothing about which configuration is better.
- **"Supported" is a proxy.** It checks coverage and that every part cites an expected document. It does not check that the facts in the answer are correct: in-app Citation validation ensures claims cite retrieved passages, not that they're the right facts. A key-fact or judge check belongs in tickets 21–22.
- **One annotator (Claude) wrote all labels and questions.** The exact-term questions in both sets were written knowing BM25 helps on identifiers, so they're reported separately and never mixed into headline numbers.
- **Strict scoring of clarifications.** A clarification is a failure even when the question is genuinely ambiguous (X-11).
- **Few mixed questions** (3 tuning, 4 held-out), so mixed results will be indicative only.
- **Shared sections.** Half the held-out questions target sections that the tuning set also uses, so the "unseen sections" subset (26 questions) is the cleaner generalisation check.
- **Model variability is large relative to the effects.** One question is about 2% of the held-out answerable set, and the pilot noise floor is 1 in 11 questions. The final comparison needs repeats (5 recommended) and should judge differences against the dense-versus-dense noise floor, not raw rates.
- **Latency is sequential, single-machine wall time,** including the classifier and agents. It's comparable across configurations, not a production measure.
- **Two answer-quality issues are outside ticket 32 and appear in every configuration:**
  - Answer Coverage over-claims on PAY-C02;
  - the classifier is unstable on T-M02.

  They'll show up equally in all configurations and should be tracked separately (tickets 21–22 / the classifier).

## 7. Recommendation

1. **Proceed to Phase B (BM25 candidate quality, fusion and context ordering) on the tuning set only.** Each iteration is judged on both retrieval metrics and the 77-question end-to-end run with 3 repeats.
2. **Adopt the acceptance rule before tuning:**
   - Compare tuned hybrid with dense on the held-out set at 5 repeats.
   - The number of questions whose majority label gets worse must not exceed the dense-versus-dense noise floor + 1.
   - Gap escalation must not drop.
   - Citation precision must not drop.
   - Median latency may rise by at most 0.3 s without reranking.
3. **Track the two non-retrieval issues** (PAY-C02 coverage over-claim, T-M02 classifier instability) separately, without fixing them inside ticket 32, so they don't hide or fake retrieval effects.
