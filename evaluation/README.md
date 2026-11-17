# Evaluation sets

Labelled questions for comparing SmartDesk's retrieval and answers (ticket 32; the basis of the Evaluation Set, tickets 21–22). They're sanitised, synthetic cases about fictional NovaTech; run outputs go to `eval-runs/`, which is git-ignored.

| File | Role | Questions | Use |
|---|---|---|---|
| `retrieval-set.yaml` | **Tuning set** | 77: 50 answerable (from `knowledge-base/planning/retrieval-checks/`), 3 mixed IT+HR, 12 exact-term, 12 gaps | Develop and tune retrieval; inspect failures freely |
| `heldout-set.yaml` | **Held-out set, frozen 2026-11-04** | 60: 38 answerable, 4 mixed IT+HR, 10 exact-term, 8 gaps | Final comparisons only; never inspect failures to tune |
| `kb-expansion-set.yaml` | **Development set** for the 16 expansion documents | 41: 32 answerable, 9 near-miss gaps | Check the new documents; inspect failures freely |
| `approved-datasets.yaml` | **Approval manifest** (D-29) | Every dataset the tools may use, pinned by SHA-256, with its approved uses | Change it on purpose whenever a dataset changes |
| `pilot-set.yaml` | **LangSmith pilot**, `meta.version` 1.0 | 12, copied from the tuning and expansion sets | The only set approved for judges and upload |
| `reference-facts.yaml` | **Reference facts, versioned** (`meta.version`, with a changelog), read against their sources | All 118 tuning and expansion questions | Factual-correctness judge; never covers the held-out set |

## The held-out set is frozen

### Answer Quality in the application

Open Discover SmartDesk > Quality Checks > Answer Quality. Choose 10, 25, 50 or 60
questions from the pinned development set, approve generation **and** model judging,
and press Run answer evaluation once. New runs automatically generate answers, run the
existing GPT-4o correctness/groundedness/relevance judges, and upload saved predictions
and scores to `smartdesk-eval-answer-quality`. Historical runs still allow separately
approved judging without repeating generation. Judges remain uncalibrated; missing or
failed scores are not treated as passes.

Generation starts with one question, then uses up to two isolated workflow workers.
Each worker has its own session and thread-filtered model-usage capture; all checkpoints
are written serially by the coordinator. BGE is warmed before the first question.
Judging uses up to two workers with cost admission before each wave. Generation limits
are checked between waves, with reservations based on the largest observed question.
Costs are estimates, not billing guarantees: at most two in-flight questions/judge calls
can exceed a threshold. Existing generation/judging thresholds are retained; a stopped
batch is marked partial rather than falsely reported as fully evaluated.

The job runs independently of Streamlit page reruns. Server interruptions keep saved
results but do not automatically resume paid calls. Duplicate IDs/stage claims prevent
repeat generation and judging. Runs are owner-scoped in `var/evaluation/answers.sqlite3`,
with generation reports under `eval-runs/answer-ui-<id>/`. Warmup time and stage durations
are stored for diagnosis. No live chat state or real Jira adapter is used by evaluation.

Uploading runs after judging in the same background job, including if the user navigates
away. The publisher verifies expected run IDs and feedback scores by reading LangSmith
back before reporting success, saving a verification receipt and experiment URL.
Failed uploads preserve local results and offer a retry without rerunning paid models.
The application omits report download buttons; saved reports remain available locally. The frozen held-out set is never read.
Offline concurrency tests establish safe scheduling, not a live speed improvement.

### New routing-only candidate set

`routing-synthetic-v1.yaml` contains **66 newly authored synthetic cases** dated 2026-11-12:
six each for IT, HR, onboarding, payroll, mixed-domain questions, small talk, unclear requests,
out-of-scope requests, ticket creation requests, ticket status, and multi-turn follow-ups.
It is separate from the KB, prompts, and existing evaluation sets; adding this file does not
train or fine-tune a model. Original model-training overlap cannot be verified.

Validation found no exact query duplicates within the file or against `retrieval-set.yaml`,
`kb-expansion-set.yaml`, `pilot-set.yaml`, `rag-eval-2-set.yaml`, and
`behaviour-controls.yaml` (case and whitespace normalised). This does not certify semantic
novelty. The frozen held-out set was not opened or compared.

The labels remain provisional references for review. At the Owner's request the dataset is
pinned in the execution manifest for **routing evaluation only**. In Discover SmartDesk,
open Quality Checks > Routing, select 25, 50, or all 66 cases, approve paid classifier calls,
and press Run routing evaluation. This does not execute agents, answer generation, retrieval,
or ticket creation. Domain selection measures the classifier's intended specialist, not actual
specialist execution. Multi-turn cases include their supplied history.

Runs are saved after each case in `var/evaluation/routing.sqlite3`, scoped to the signed-in
account. Duplicate run IDs cannot execute twice. Three consecutive model errors stop a batch;
partial results remain available. Browser/server interruption does not automatically resume or
retry the batch. The page shows requested case counts and retry allowance, not a dollar estimate
or spending cap. Review provider billing for actual cost. Results can be downloaded as JSON;
the routing page automatically syncs saved results to LangSmith when credentials are configured.
Each published run has an Open experiment in LangSmith button. Failed uploads retain local
results and provide a retry button; model calls are not repeated. The frozen held-out set remains excluded.
Do not pass this routing schema to `eval_answers` or `eval_retrieval` as-is.

To publish an already completed synthetic routing report without repeating model calls:
`uv run python -m smartdesk.tools.publish_routing --results <downloaded-report.json>` prepares
an inspectable bundle under `eval-runs/publish-routing-<id>/`. Add `--upload` to explicitly
publish its synthetic examples, predictions, and deterministic intent/domain scores to a
separate `smartdesk-eval-routing-*` experiment. `--verify-only` reads back existing uploaded
results. Routing publishing is approved in the manifest against its pinned expected labels;
model judging remains unapproved. Saved upload receipts contain dataset and experiment links.

No live accuracy results exist yet. Implementation checks use mocked classifiers.
Once used to tune prompts, it must be treated as development data, rather than an unseen test.

## Frozen held-out handling

- It was written from the Knowledge Base alone, before any retrieval tuning, without running retrieval or answering on its questions.
- **SHA-256** (UTF-8, LF line endings): `2b252203da43775b6469f16fdbd80ff9c2b55b2f67e7eaa778d4a12194486afb`. `tests/test_evaluation_sets.py` fails if the file changes. A changed set is a new set: give it a new file name and date, and never overwrite this one.
- **Separation from tuning:** no question text is shared with the tuning set (also tested).
  - 26 of its 52 answerable, mixed and exact-term questions target a section that some tuning question also targets, asking about a different aspect.
  - The other 26 target sections the tuning set never uses (23 answerable, 3 exact-term). The end-to-end tool reports them separately as "unseen sections".

**After the KB expansion:** the held-out set was written against the 18-document Knowledge Base and stays unchanged. Its labels can't credit a new document that also answers a question, so its retrieval scores can understate results on the 34-document index. Any new labels belong in a new, dated set.

## Labels

- `relevant`: the Chunks (stable IDs, ADR-0007) that answer the question.
- `parts`: for mixed questions, the relevant Chunks of each part. Both parts must be supported.
- Gaps have no relevant Chunks: they must not be answered, and must get an Escalation Offer.

## Reference facts

Each entry's `basis` says what it can support, as defined at the top of the file:

| Basis | Full credit needs |
|---|---|
| `direct` | The reference facts |
| `rule_based` | The rule; no figure or date is required, and `must_not_assert` lists what the rule doesn't support |
| `partial_only` | The facts and `full_credit_requires`; the expected coverage is partially answered, with an offer |
| `gap` | Saying that what was asked isn't covered; the covered facts alone don't count, and an offer is still expected |

Bundles record the version they used. Change the version and add to the changelog whenever an entry changes.

## Tools

- Retrieval only: `uv run python -m smartdesk.tools.eval_retrieval --set evaluation/retrieval-set.yaml --modes dense hybrid`
- End to end: `uv run python -m smartdesk.tools.eval_answers --set evaluation/retrieval-set.yaml --configs dense --repeats 3`. Always uses mock ticketing and a temporary ledger, so it never writes to Jira.
- **Stopping and resuming:** each finished run is saved to `eval-runs/<run-id>/runs.jsonl`, so a stop loses at most the run in flight.
  - Stop gracefully: create a file named `STOP` in that folder, or press Ctrl-C once.
  - Continue: `--resume <run-id>` makes only the missing calls, and refuses if the set, Knowledge Base, code or settings changed.
  - Results without model calls: `--summarise <run-id>`, also for a partial run.
  - Spend limit: `--max-cost <USD>` stops gracefully at that estimated total.
- **Scores and LangSmith preparation (offline):** `uv run python -m smartdesk.tools.eval_publish --results eval-runs/answers-<run>.json`. It prints routing, escalation, retrieval, citation, latency and cost results with sample sizes and failing questions, and writes the exact upload to `eval-runs/publish-<label>/bundle.json`.
  - Uploading needs `--upload --confirm-dataset <name>`, and goes only to `smartdesk-eval-*` datasets and experiments.
- **Judges (plan only by default):** `uv run python -m smartdesk.tools.eval_judges --results eval-runs/answers-<run>.json` prints the calls a run allows and their estimated cost, with no model calls.
  - Paid execution needs `--execute --max-cost <USD> --confirm-calls <N>`.
  - Runs saved before `reply_text` existed have only the start of each reply, so they get deterministic scores but no judging.

Scores use the set's current labels, so a run saved before a label changed can differ from the `label` stored in it.

## Approved datasets only (D-29)

Every tool above calls `smartdesk.evaluation.guard.require_approved` before reading a set's questions. A set is used only if:

- it is `evaluation/<name>` for a name listed in `approved-datasets.yaml`;
- its SHA-256 (LF line endings) matches the pinned value;
- its `meta.version` matches;
- the manifest approves it for that use: `evaluate` (run or score offline), `judge` (`eval_judges --execute`) or `publish` (`eval_publish --upload`).

Any other or modified set is refused, with a message that names the file and the reason, never a question.

- **Approved uses:** only `pilot-set.yaml` may be judged or uploaded. The development sets are approved for `evaluate` only.
- **Changing a set:** after editing a set, update its entry here in the same reviewed change; for the pilot, bump its version too.
- **The held-out set** is refused by name before anything is opened, and refused by content under any other name. The manifest can't list it. No tool reads it.

## The held-out set in the test suite (D-30)

- **Routine runs** read only the file's bytes, in the two tests marked `heldout_checksum`, to check the frozen hash.
- **A suite-wide block** in `tests/conftest.py` fails any other test that opens the file.
- **Semantic checks** that need its questions are Phase C validation: shape, labels, no overlap with the tuning and expansion sets, and no shared IDs with the reference facts. They live in `tests/test_heldout_validation.py` and are skipped unless the Owner authorises a run:

  ```bash
  SMARTDESK_HELDOUT_VALIDATION=1 uv run pytest -m heldout_validation
  ```

## Metric denominators (D-32)

Each metric counts only the questions it applies to: a score that doesn't apply is absent, never zero. "n" in every report is that count.

| Metric | Counts | Doesn't count |
|---|---|---|
| Routing: intent | Every question | |
| Routing: agent | Every question that reached answering and has expected Chunks; mixed expects "mixed" | Gaps |
| Escalation correct | Every question | |
| False confident answer | Gaps and `partial_only` questions | Fully answerable questions |
| Hit@1, hit@5, MRR | Single-domain questions with expected Chunks, fully or partially answerable. A hit is any Chunk of any evidence group | Mixed (joined searches have no ranks); gaps; runs that retrieved nothing |
| Recall@5 (`retrieval_recall_at_5`) | Same as hit@5. The share of required evidence groups found in the first 5 passages; alternatives within a group are interchangeable | Same as hit@5 |
| Recall (`retrieval_recall`, older) | As hit@5, plus mixed. Every listed Chunk over the whole recorded list, which can hold up to 7 passages | Gaps |
| Domain coverage (`retrieval_domain_coverage`) | Mixed questions only: 1 if every domain's evidence was retrieved | Everything else |
| Citation present | Answered or partially answered replies | Unanswered replies |
| Citation valid, precision | Replies with Citations | Replies without Citations |
| Factual correctness (judge) | Every reply, including fixed "no information" wording | Runs that failed |
| Groundedness, relevance (judges) | Replies with model-written answer text | Fixed wording: nothing to grade |

**Alternatives versus required evidence.** A set's `evidence` field holds groups of Chunks:
- `[[A, B]]`: A and B are alternatives. Either one independently supports the answer.
- `[[A], [B]]`: both are required, because each states different required facts.

Reference `sources` list every Chunk accepted as a citation. Factual correctness is graded against `facts`, which are always required, and never against `supplementary`.

## Combined cost cap for an experiment

1. Run the pilot with `eval_answers --set evaluation/pilot-set.yaml --max-cost <USD>`.
2. Plan the judges with `eval_judges --results <run>`, which makes no model calls.
3. Run them with `eval_judges --results <run> --execute --total-cap <USD> --confirm-calls <N>`.

`--total-cap` subtracts the run's recorded application cost and any earlier judge spend. Each judge call is then projected at the larger of its estimate and the costliest call recorded so far, including calls from earlier runs.

**Limits of the cap:**
- It's a strong guard, not a guarantee: the first call of a plan is projected from its estimate alone, and `eval_answers --max-cost` can be passed by the run in flight.
- Query embeddings aren't counted, at well under US$0.001.

Routing experiments publish per-case intent, domain, and exact-route correctness. Summary
feedback includes exact-match accuracy, IT/HR precision/recall/F1 with mixed-domain membership,
per-category accuracy and case counts, error rate, and median/nearest-rank P95 latency.
Errors count as incorrect; undefined precision/recall/F1 are omitted. Partial runs describe
recorded cases only. These are classifier-selection metrics, not specialist execution scores.
Existing saved runs receive the metrics on the next routing-page sync without model calls.

The LangSmith Summary Feedback chart now publishes only overall exact-match accuracy,
HR precision, HR recall, HR F1, and IT F1. Detailed metrics remain in saved reports under
`summary_metrics`; per-question feedback is unchanged.


Answer Quality now uses one `answer-quality-60.yaml` set with no type selector. Its 60
unique questions combine 12 existing RAG scenarios and 48 FAQ-derived questions from all
34 KB documents, with sources and reference facts pinned in
`answer-quality-60-references.yaml`. This is a KB-derived development set, not a held-out
benchmark or an independently human-reviewed reference set. No frozen held-out questions
were read. Existing sets and reports remain available for historical runs. Generation
uses the existing estimated spending threshold and can stop early; selecting 60 questions
does not bypass safety limits or approval for paid generation/judging.


The current 60-question Answer Quality set publishes to `smartdesk-eval-answer-quality`.
Completed generation runs and subsequent judging results sync automatically when the
Answer Quality page is open and LangSmith is configured. Upload failures retain local
results and show a retry action. Historical 12-question datasets keep their original
identities and links. Sync never repeats generation or judge calls. Saved reports remain available locally; the UI omits download actions.

Answer Quality experiments use `Answer Quality - <case count> questions - <short ID>` names,
with stable trace/feedback IDs and preserved experiment links. Saved-run labels show the
creation time in America/Los_Angeles rather than a YAML filename.

The Retrieval subtab uses `retrieval-checks-v1.yaml`: 74 development questions derived from
the existing labeled tuning set, including typo/paraphrase variants. It does not read the frozen
held-out set. Batches of 10, 25, 50, or all questions interleave question groups and KB domains.
Run approval covers query embeddings and any configured model reranking; no answers, judge
calls, or tickets are generated. The application shares its already-open index and preserves
the existing cosine confidence threshold. Each query embeds once across diagnostic stages.

Stage tables score dense, raw BM25, production fusion (including its cosine safeguards),
and configured reranking before the final confidence gate. Hit@3 requires any labeled source
in the first three results; Recall@3 measures the fraction of labeled chunks found there;
MRR uses the first relevant result in the returned list. Unsupported questions are excluded
from ranking metrics. Retrieval success requires an accepted relevant result for supported
questions or rejection for unsupported ones. Search errors count against overall success;
failed stage scores are unavailable, not fabricated. This is a global, single-query retrieval
check, not a test of routing, query rewriting, or answer generation.

Owner-scoped checkpoints live in `var/evaluation/retrieval.sqlite3`. Completed/partial saved
results automatically publish to `smartdesk-eval-retrieval` when LangSmith is configured.
Stable example, trace, and feedback IDs allow upload retries without repeating searches.
Publishing verifies prediction and per-question feedback read-back before marking success.
The subtab includes experiment links, four headline metrics, stage scores, question details,
category scores, and a collapsed full report; it does not expose a download action.
