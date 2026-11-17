# Knowledge Base expansion: validation

Date: 2026-11-04. Index: 34 documents, 318 Chunks, fingerprint `5c27a3608a0e33ca` (the staging index, after all review corrections), `text-embedding-3-small`. Top 5, gate 0.35, global scope. Run outputs: `eval-runs/retrieval-*-kb34-*.json` (git-ignored). The held-out set wasn't opened or run.

## Chunk counts

| Domain | Documents (before → after) | Chunks (before → after) |
|---|---:|---:|
| IT Support | 5 → 10 | 40 → 88 |
| HR Policies | 7 → 11 | 74 → 116 |
| Onboarding | 3 → 6 | 26 → 51 |
| Payroll & Compensation | 3 → 7 | 23 → 63 |
| **Total** | **18 → 34** | **163 → 318** |

## Current result: after all review corrections

Measured on staging, with the current labels. Global scope.

| Set and mode | n | hit@1 | hit@5 | MRR@5 | Gap gate pass (lower is better) |
|---|---:|---:|---:|---:|---:|
| Tuning, dense, answerable | 50 | 0.86 | 1.00 | 0.920 | |
| Tuning, dense, exact-term | 12 | 0.75 | 1.00 | 0.861 | |
| Tuning, dense, gaps | 12 | | | | 0.83 |
| Expansion, dense, answerable | 32 | 0.75 | 1.00 | 0.859 | |
| Expansion, dense, gaps | 9 | | | | 0.89 |
| Tuning, hybrid, answerable | 50 | 0.86 | 1.00 | 0.920 | 0.83 |
| Tuning, hybrid, exact-term | 12 | 0.83 | 1.00 | 0.917 | |
| Expansion, hybrid, answerable | 32 | 0.75 | 1.00 | 0.859 | 0.89 |

**Against the run before the review corrections:** the tuning set has no rank or gate changes. The expansion set has one regression: K-ON05 moved from rank 1 to rank 3, which lowers its hit@1 from 0.78 to 0.75. All its top five are from ON-06, and the labelled Chunk's cosine moved from 0.617 to 0.605, below two close neighbours at 0.611 and 0.608. It's caused by the R2 wording, stays in the top 5, and wasn't tuned around.

**Against the 18-document baseline:** three questions rank lower, and all stay in the top 5: IT-Q05 (1 to 4), IT-Q08 (1 to 2), ON-Q01 (1 to 2). A new document outranks the labelled one in each.

The tables below record how the first drafts were corrected.

## Tuning set, dense

| Measure | 18 documents, old labels | 34 documents, first drafts, old labels | 34 documents, after audit, old labels | 34 documents, after audit, 3 labels added |
|---|---:|---:|---:|---:|
| Answerable hit@1 (n = 50) | 0.88 | 0.82 | 0.84 | 0.86 |
| Answerable hit@5 | 1.00 | 0.96 | 0.98 | 1.00 |
| Answerable MRR@5 | 0.926 | 0.880 | 0.900 | 0.920 |
| Exact-term hit@1 (n = 12) | 0.75 | 0.75 | 0.75 | 0.75 |
| Exact-term hit@5 | 1.00 | 0.83 | 0.83 | 1.00 |
| Exact-term MRR@5 | 0.829 | 0.792 | 0.792 | 0.861 |
| Gap gate pass (n = 12; lower is better) | 0.83 | 0.83 | 0.83 | 0.83 |

The third column is the like-for-like measure. The label additions (PAY-Q05, X-03, X-11) are Chunks that state the answer, but they also raise the score, so read both columns. The first-rank loss is real and expected: more documents now compete, and in IT-Q05, IT-Q08 and ON-Q01 a new document outranks the labelled one, which stays in the top 5.

## Other modes and sets

| Set and mode | hit@1 | hit@5 | MRR@5 | Gap gate pass |
|---|---:|---:|---:|---:|
| Tuning, hybrid, answerable | 0.86 | 1.00 | 0.920 | 0.83 |
| Tuning, hybrid, exact-term | 0.83 | 1.00 | 0.917 | |
| Expansion, dense, answerable (n = 32) | 0.78 | 1.00 | 0.880 | 0.88 (n = 8) |
| Expansion, hybrid, answerable | 0.78 | 1.00 | 0.880 | 0.88 |

Dense remains the default. Hybrid's settings were tuned on 18 documents and haven't been re-tuned.

## Not yet shown

- **Gaps at answer level.** The gate lets 10 of 12 tuning gaps and 8 of 9 expansion gaps through, so they rely on grounding and coverage. No model answers were generated on the 34-document index.
- **Held-out comparison.** See `evaluation/README.md`.
