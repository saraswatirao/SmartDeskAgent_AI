# RAG evaluation 2, run 1: 12 new synthetic questions

Date: 2026-11-05 (D-32). One run, as approved. Fictional NovaTech; no real employee data.

## Setup

| Item | Value |
|---|---|
| Dataset | `evaluation/rag-eval-2-set.yaml` v1.0, SHA-256 `3bada327…5427` |
| References | `rag-eval-2-references.yaml` v1.0, SHA-256 `36b9329c…45eb`; pinned with the dataset, 12 entries approved |
| Knowledge Base and index | Fingerprint `5c27a3608a0e33ca`: 34 documents, 318 Chunks |
| Application settings | Unchanged: dense retrieval, no reranking, top_k 5, min score 0.35, gpt-4o-mini |
| Ticketing | In-memory mock, temporary ledger; nothing created |
| Tracing | Off |
| Held-out set | Not opened |
| Judges | GPT-4o, **preliminary and uncalibrated**: labelled so in LangSmith feedback and provenance |

**LangSmith:**
- **New dataset** `smartdesk-eval-synthetic-rag-eval-2-set-3bada327`: <https://smith.langchain.com/o/5b5a610a-2485-46a9-b65d-4058cae07bbc/datasets/dfb5cdd9-8eb1-4a0d-aee1-45b3360f2c0f>
- **New experiment** `smartdesk-eval-rag-eval-2-run-1-dense`: <https://smith.langchain.com/o/5b5a610a-2485-46a9-b65d-4058cae07bbc/projects/p/f68e4bdd-2485-440b-bb7c-eddc5ed477c5>
- Uploaded 12 examples, 12 runs and 148 feedback items; read back afterwards.
- The pilot dataset and its experiments still hold 12 examples and 12 runs, unchanged.

## Model calls, tokens and cost

Against a US$0.15 combined estimated-cost cap:

| Part | Calls | Tokens | USD |
|---|---:|---|---:|
| Application | 44 gpt-4o-mini calls, plus query embeddings | 46,889 in / 1,887 out; 253 embedding | 0.0082 |
| GPT-4o judges | 28 (plan estimate US$0.0692) | Not recorded per call: the judge tool stores cost only | 0.0446 |
| **Total** | | | **0.0528** |

## Metrics

"n" is the number of questions the metric applies to; see `evaluation/README.md` for the denominator rules.

| Metric | Result | n | Fails |
|---|---:|---:|---|
| Routing intent | **10 / 12** | 12 | R2-ON02 → ticket request; R2-PA01 → ticket status check |
| Routing agent | **6 / 8** | 8 (excludes misrouted and gaps) | R2-IT02 sent to both agents; R2-ON01 recorded no agent |
| Escalation correct | **11 / 12** | 12 | R2-PA01. R2-ON02 counts as correct only because an answerable question shouldn't get an offer; it was misrouted, not answered |
| False confident answer | **0 / 3** | 3 (2 gaps + 1 partial) | |
| Retrieval hit@1 | **7 / 7** | 7 single-domain questions that reached retrieval | |
| Retrieval MRR | **1.000** | 7 | |
| Recall@5 (evidence groups) | **0.929** | 7 | R2-IT02: 1 of its 2 required sections in the top 5 (the other at position 6) |
| Mixed-domain coverage | **1 / 1** | 1 | |
| Citation present / valid | **8 / 8** each | 8 replies with answer text | |
| Citation precision (expected documents) | **0.938** | 8 | R2-IT02 also cited ON-05 |
| Factual correctness (judge) | **9 pass, 1 partial, 2 fail** | 12 | R2-IT02 partial; R2-ON02 and R2-PA01 fail |
| Groundedness (judge) | **8 / 8** | 8 replies with model-written text | |
| Answer relevance (judge) | **8 / 8** | 8 | |
| Latency, all 12 | Median 4.3 s, max 7.2 s | 12 | |

**Not scored:**
- Groundedness and relevance for the 4 fixed-wording replies (2 gaps, 2 misrouted). They make no claims to grade, so 8 judge calls were skipped by design.
- Retrieval for the 2 misrouted questions, which never searched, and for the 2 gaps.

## Per question

| ID | Difficulty | Result |
|---|---|---|
| R2-IT01 | Easy | Pass on every metric |
| R2-IT02 | Challenging | **Partial.** Routed to both agents, though IT-only, so two searches ran. The second required section landed at position 6. The reply gave the 5-day removal and 5-day turnaround but **omitted the NovaLearn security-training requirement**, and also cited ON-05 |
| R2-HR01 | Easy | Pass |
| R2-HR02 | Medium | Pass: insurer claim, not expense or payroll |
| R2-ON01 | Medium | Correct and fully judged pass, but no specialist agent was recorded: a routing-agent miss |
| R2-ON02 | Challenging | **Fail: misrouted** as a ticket request. SmartDesk asked for an email to raise a ticket, so the helpdesk guidance was never given. Mock ticketing; nothing created |
| R2-PY01 | Easy | Pass; cited both valid alternatives (PAY-06, HR-03) |
| R2-PY02 | Easy | Pass; cited both valid alternatives (PAY-04, PAY-01) |
| R2-PA01 | Challenging | **Fail: misrouted** as a ticket status check ("To look up your tickets, I need your email address"). The partial-answer behaviour and the off-cycle trap were never reached |
| R2-MX01 | Challenging | Pass: both domains retrieved and answered |
| R2-G01 | Medium | Pass: no information, ticket offer, no invented benefit |
| R2-G02 | Challenging | Pass: no information, ticket offer, no invented dress code |

## Compared with the 12-question pilot

**The two datasets hold different questions, so these scores aren't directly comparable.** The second set is deliberately harder:
- 5 challenging questions;
- a mixed question;
- a partial answer with a near-miss trap;
- two new gap topics.

| Measure | Pilot run 1 | Pilot run 2 | RAG eval 2 |
|---|---:|---:|---:|
| Factual correctness (pass) | 11 / 12 | 12 / 12 | 9 / 12 (+1 partial) |
| Groundedness | 8 / 8 | 9 / 9 | 8 / 8 |
| Answer relevance | 8 / 8 | 8 / 9 | 8 / 8 |
| Routing intent | 12 / 12 | 12 / 12 | 10 / 12 |
| Escalation correct | 11 / 12 | 12 / 12 | 11 / 12 |
| Hit@1 | 4 / 9 | 4 / 9 | 7 / 7 |
| Total cost | US$0.050 | US$0.054 | US$0.053 |

**What's new here:** the classifier, not retrieval or grounding, caused both outright failures. Two plainly informational questions were taken for ticket actions:
- "the app still won't let me in" → a ticket request;
- "when will my approved claim be paid" → a ticket status check.

The pilot sets never exercised that.

## Limits

- One run per question: single samples, not rates.
- The judges are uncalibrated.
- Judge tokens aren't recorded.
