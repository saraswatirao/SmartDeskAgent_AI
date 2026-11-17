# LangSmith pilot 1: results

Date: 2026-11-05 (D-31). Run once, as approved. Synthetic questions about fictional NovaTech.

## Setup

| Item | Value |
|---|---|
| Dataset | `evaluation/pilot-set.yaml` v1.1, SHA-256 `def4aa22…6e79`, pinned; 12 questions, 1 run each |
| Reference facts | `reference-facts.yaml` v1.2, SHA-256 `47415809…c40d`, pinned; 12 entries approved |
| Knowledge Base and index | Fingerprint `5c27a3608a0e33ca`: 34 documents, 318 Chunks; the run used the current KB |
| Application settings | Dense retrieval, no reranking (defaults unchanged); gpt-4o-mini |
| Ticketing | In-memory mock, temporary ledger; no Jira calls |
| Tracing | Off |
| Judges | GPT-4o, uncalibrated: no judge has been checked against a manual review |
| Held-out set | Not opened |

**LangSmith:**
- Dataset `smartdesk-eval-synthetic-pilot-set-def4aa22`: <https://smith.langchain.com/o/5b5a610a-2485-46a9-b65d-4058cae07bbc/datasets/3d5fd7cd-1b66-4311-aea0-40b08c14f5ed>
- Experiment `smartdesk-eval-20261105T201504Z-langsmith-pilot-dense`: <https://smith.langchain.com/o/5b5a610a-2485-46a9-b65d-4058cae07bbc/projects/p/d9660c5f-adb9-403c-beb8-bcc7db91a0d9>
- Uploaded: 12 examples, 12 runs, 149 feedback items. Read back afterwards: 12 examples, 12 runs.
- The experiment is separate from the application's trace project.

Local files:
- `eval-runs/answers-20261105T201504Z-langsmith-pilot.json`
- `eval-runs/judges-20261105T201504Z-langsmith-pilot.jsonl`
- `eval-runs/publish-20261105T201504Z-langsmith-pilot/bundle.json`

## Cost

Against a combined US$0.10 estimated-cost cap:

| Part | Calls | USD |
|---|---:|---:|
| Application, 12 questions | 49 model calls | 0.0086 |
| GPT-4o judges | 28 (plan estimate US$0.0663) | 0.0418 |
| **Total** | | **0.0504** |

Query embeddings aren't counted by the harness (well under US$0.001).

## Results

| Measure | Result | n |
|---|---:|---:|
| Factual correctness (judge) | **11 / 12 pass**: X-10 fail | 12 |
| Groundedness (judge) | 8 / 8 pass | 8 |
| Answer relevance (judge) | 8 / 8 pass | 8 |
| Answerable questions supported, citing an expected document | 8 / 8 | 8 |
| Escalation correct | 11 / 12: X-10 expected partial, got "no information" | 12 |
| False confident answers on gaps | 0 / 3 | 3 |
| Routing | 12 / 12 | 12 |
| Citations: present, valid ID, expected document | 8 / 8 each | 8 |
| Retrieval hit@5 / hit@1 / MRR (answerable) | 1.00 / 0.50 / 0.72 | 8 |

Hit@1 missed IT-Q05, K-PY03, ON-Q01 and PAY-Q01, but each was found in the top 5.

**Latency:** median 4.8 s on answerable questions; p95 8.2 s.

**Missing scores, absent rather than zero:**
- Groundedness and relevance for the 4 replies with fixed wording: X-10, HR-G01, K-G01 and K-G07. Those replies make no factual claim to grade, so 8 judge calls were skipped by design.

## Failures

- **X-10, "Who sits on the Internal Committee?"** The reply was "no information" with an offer. The approved reference expects a partial answer: at least half the members must be women, and the documents don't name them.
  - The judge's fail is correct.
  - The model's choice varies between runs: earlier runs were partial 2 of 2, and a single earlier run gave "no information".
- **No errors:** no failed runs or judge calls.
- **Not exercised:** K-G07's clarification instability didn't show in this single run.

## Limits

- One run per question, so these are single samples, not rates.
- The judges are uncalibrated.
- The scores reflect the approved v1.2 rules: for example, K-IT01's reconnection step was supplementary.
