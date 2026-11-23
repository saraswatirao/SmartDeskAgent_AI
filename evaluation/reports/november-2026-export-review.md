# Saved evaluation export review

Reviewed on 18 November 2026. This report summarizes existing CSV exports and subsequent manual UI observations. No new model calls or automated tests were run for this review.

## Provenance

| Export supplied by the project owner | Scope |
| --- | --- |
| `smartdesk-eval-retrieval-a3e5c85e.csv` | 10 questions, including 9 answerable and 1 unsupported question |
| `Answer_Quality_-_25_questions_-_79f71f90.csv` | 25 answer-quality questions |

Scores were read from the CSV feedback fields. The source exports remain outside the repository; this report records aggregate results and observations rather than reproducing trace payloads. The export names identify the reviewed experiments. This review did not independently verify remote LangSmith records or establish a shared configuration between the two experiments.

## Retrieval comparison

All ranking metrics below use the same nine answerable questions. The unsupported question has no ranking feedback and is excluded from these averages.

| Stage | Hit@1 | Hit@3 | MRR | Recall@3 |
| --- | ---: | ---: | ---: | ---: |
| Dense search | 7/9 | 9/9 | 0.889 | 1.000 |
| BM25 search | 8/9 | 9/9 | 0.926 | 0.944 |
| Hybrid fusion | 8/9 | 9/9 | 0.944 | 0.944 |
| Reranking | 9/9 | 9/9 | 1.000 | 1.000 |
| Current pipeline reported by the export | 9/9 | 9/9 | 1.000 | 1.000 |

For the first-day and payday questions, the first relevant passage moved from second place in dense search to first place after reranking. This is evidence of improved ranking on the sampled questions, not a general accuracy claim. Recall@3 was unchanged between dense and the final pipeline.

The unsupported question, "Can I encash my unused earned leave?", was accepted by the retrieval gate. A relevant-looking passage passing that gate does not itself prove that a generated answer was fabricated; this retrieval experiment did not evaluate generated answers. It does show that the gate did not reject this unsupported question.

## Answer-quality results

| Measure | Result | Scored questions |
| --- | --- | ---: |
| Factual correctness | 20 pass, 1 partial, 4 fail; mean score 0.820 | 25 |
| Groundedness | 21 pass | 21 |
| Answer relevance | 18 pass, 3 partial; mean score 0.929 | 21 |
| Escalation correct | 20 pass, 5 fail | 25 |
| Intent routing | 22 pass, 3 fail | 25 |
| Agent routing | 19 pass, 3 fail | 22 |
| Citation present | 21 pass | 21 |
| Citation valid | 22 pass | 22 |
| Citation precision | Mean 0.856 | 22 |
| Retrieval hit@1 | 20/23 | 23 |
| Retrieval hit@5 | 22/23 | 23 |
| Runtime errors | None recorded | 25 |

Model-judge scores are uncalibrated development measurements. Missing feedback is not counted as success. The false-confident-answer metric was scored on only one question (score 0); it cannot support a broad claim that hallucinations never occur.

## Subsequent manual deployment checks

Saved evaluation scores were not rewritten following code changes. Individual UI checks are separate observations, not a rerun of the evaluation.

| Scenario | Manual observation |
| --- | --- |
| Vendor offers concert tickets | Correct conduct guidance and citation in the checked attempt |
| Compensatory off about to lapse | Correct 60-day rule and HR business partner guidance in the checked attempt |
| Concern about the HR business partner | After updating the confidential query, included Speak Up and referral to another HR business partner |
| Approved application access still failing | After updating intent instructions, returned documented IT contact and required details without creating a draft |
| Additional fully remote weeks | Correct four-week rule and exceptional-circumstances contact in the checked attempt |
| Late expense claim | Correct deadline/contact guidance, but unnecessary partial-answer wording and ticket offer remain |
| Third-child insurance | Correct two-child limit and HR contact, but unnecessary partial-answer wording and ticket offer remain |
| First-week manager check-in | Omitted access problems and unnecessarily offered escalation |
| Anonymous harassment reporting | Explained anonymous Speak Up reports but omitted the named written Internal Committee complaint distinction |

Live external API outages and model retry/fallback behavior were not demonstrated. These observations do not establish repeatability, held-out performance, or a guaranteed rubric score.
