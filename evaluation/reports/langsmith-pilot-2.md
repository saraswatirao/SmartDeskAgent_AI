# LangSmith pilot 2: second independent run

Date: 2026-11-05. One run, as approved, to measure consistency against pilot 1 (`langsmith-pilot-1.md`). Synthetic questions about fictional NovaTech.

## Checks before execution

All passed:

| Check | Value |
|---|---|
| Dataset | `pilot-set.yaml` v1.1, SHA-256 `def4aa22…6e79`: matches its pin |
| References | `reference-facts.yaml` v1.2, SHA-256 `47415809…c40d`: matches its pin; all 12 entries approved |
| Approval guard | Evaluate, judge and publish allowed |
| Knowledge Base | Fingerprint `5c27a3608a0e33ca` = live index |
| Settings | Dense, no reranking, top_k 5, min score 0.35; gpt-4o-mini, gpt-4o fallback |
| Ticketing and tracing | Mock ticketing, temporary ledger; tracing off |
| Held-out set | Not opened |

**Fresh answers, not cached:**
- A new run ID and 49 new application model calls; the application has no answer cache.
- Its manifest matches pilot 1 on dataset, KB, code hash, models, retrieval and chunking.
- 7 of 12 replies are word-for-word the same as pilot 1: 3 are fixed "no information" wording, and some answers are near-deterministic.

## LangSmith

Same dataset, new experiment:

- **Dataset** `smartdesk-eval-synthetic-pilot-set-def4aa22` (12 examples, no new ones added): <https://smith.langchain.com/o/5b5a610a-2485-46a9-b65d-4058cae07bbc/datasets/3d5fd7cd-1b66-4311-aea0-40b08c14f5ed>
- **Pilot 2** `smartdesk-eval-pilot-run-2-independent-dense` (12 runs, 154 feedback items): <https://smith.langchain.com/o/5b5a610a-2485-46a9-b65d-4058cae07bbc/projects/p/bef444bf-92b9-4aae-961c-5de6bb9a22f4>
- **Pilot 1, for comparison** `smartdesk-eval-20261105T201504Z-langsmith-pilot-dense`: <https://smith.langchain.com/o/5b5a610a-2485-46a9-b65d-4058cae07bbc/projects/p/d9660c5f-adb9-403c-beb8-bcc7db91a0d9>

## Metrics

| Measure | Pilot 1 | **Pilot 2** |
|---|---:|---:|
| Factual correctness (judge, uncalibrated) | 11 / 12 | **12 / 12** |
| Groundedness (judge) | 8 / 8 | **9 / 9** |
| Answer relevance (judge) | 8 / 8 | **8 / 9**: X-10 fail |
| Routing (intent and agent) | 12 / 12 | **12 / 12** |
| Escalation correct | 11 / 12 | **12 / 12** |
| False confident answers on gaps | 0 / 3 | **0 / 3** |
| Citations: present, valid ID, expected document | 8 / 8 | **9 / 9** |
| Retrieval hit@1 (answerable / X-10) | 0.50 / 0 | **0.50 / 0** |
| Retrieval MRR (answerable / X-10) | 0.719 / 0.50 | **0.719 / 0.50** |
| Latency, all 12: median / max | 4.5 / 8.2 s | **4.6 / 7.8 s** |
| Application cost | US$0.0086 | **US$0.0086** |
| Judge cost (calls) | US$0.0418 (28) | **US$0.0456 (30)** |
| **Total cost** | US$0.0504 | **US$0.0542** |

Pilot 2's judge plan estimate was US$0.0716, inside the US$0.10 combined cap. Query embeddings aren't counted (well under US$0.001).

## What changed between the runs

- **The only behavioural change was X-10, "Who sits on the Internal Committee?".**
  - Pilot 1 gave "no information" with an offer.
  - Pilot 2 gave the expected partial answer: at least half must be women, the KB only partly covers it, and an offer.
  - That moved factual correctness and escalation to 12 of 12, and added 2 judge calls.
- **New judge finding:** answer relevance failed X-10, saying it "does not directly answer who sits on the committee". Under the approved `partial_only` basis this is the best answer the KB allows. The relevance judge doesn't take the basis into account, so this fail reflects the evaluator definition, not the application. The definition was reused unchanged, as approved.
- **Retrieval is identical across the runs**, as expected with dense retrieval on the same index. The hit@1 misses, all in the top 5: IT-Q05, K-PY03, ON-Q01, PAY-Q01 and X-10.

## Missing scores

Absent, not zero:
- Groundedness and relevance for the 3 gap replies (HR-G01, K-G01, K-G07). These are fixed wording with no claims, so 6 calls were skipped by design.

## Limits

- Two runs per question are evidence of consistency, not a rate.
- The judges are uncalibrated.
