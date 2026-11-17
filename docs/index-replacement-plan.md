# Live index replacement plan

**Status:** swap done 2026-11-04, results in `evaluation/reports/kb34-gap-evaluation.md`. The rollback files are kept until the Owner signs off (step 7). This remains the record of how it was done and how to roll back.

**Staging at 2026-11-04, after all review corrections:** fingerprint `5c27a3608a0e33ca`, 34 documents, 318 Chunks. Steps 2 and 3 are done (`evaluation/reports/kb-expansion-validation.md`). They need repeating only if the KB changes again, which step 2's fingerprint check will show.

**Goal:** move the live index from 18 documents and 163 Chunks to 34 documents and about 318 Chunks, keeping the old index until the new one passes validation.

## Why not simply run `ingest`?

1. **It deletes the old index on success.** `_replace` removes the previous index straight after installing the new one, so there'd be nothing to roll back to. This plan moves folders by hand instead, and deletes nothing.
2. **The old index alone isn't a rollback.** SmartDesk refuses an index whose fingerprint doesn't match its Knowledge Base (rehearsed: `IndexUnavailableError`). Rolling back therefore needs the old KB as well. The KB at git `HEAD` has been verified to give the live index's fingerprint, `24accf5aa6585906`, so it can be restored exactly.
3. **The new documents aren't committed.** They exist only in the working tree, so the plan snapshots them too.

**Rehearsed offline on a throwaway copy:** a moved staging index opens correctly (318 Chunks, 34 documents) and a mismatched KB is refused. The live index couldn't be copied for this rehearsal, because the running app locks it.

## Steps

Run from the repository root in Git Bash. Set `LANGSMITH_TRACING=false` first, so nothing here reaches the application's trace project.

### 0. Preconditions (stop if any fails)

- The Owner has approved the swap and confirmed that the app is stopped. The review findings are decided (`knowledge-base/planning/kb-expansion-review.md`).
- `tasklist | grep -i streamlit` finds nothing.
- `cat var/index/qdrant/.lock` works. "Device or resource busy" means the index is still locked.

### 1. Snapshot both Knowledge Bases (no API calls)

```bash
mkdir -p var/rollback
git archive HEAD knowledge-base/documents | tar -x -C var/rollback   # the 18-document KB
mv var/rollback/knowledge-base var/rollback/kb-18doc
cp -r knowledge-base var/rollback/kb-34doc-working-tree             # uncommitted work
md5sum var/index/manifest.json   # expect e179ff60af22e5539cf321ac4eb88913
```

Check that `var/rollback/kb-18doc/documents` gives `24accf5aa6585906` with `load_chunks` and `_fingerprint`.

### 2. Make staging current

Compare the current KB's fingerprint with `var/index-kb34-staging/manifest.json`. If review fixes changed the KB, they will differ, so rebuild staging. This is the only step that embeds the KB: about 318 Chunks, roughly US$0.001.

```bash
SMARTDESK_INDEX_DIR=var/index-kb34-staging uv run python -m smartdesk.tools.ingest
```

### 3. Validate staging before touching anything live

- The manifest shows 34 documents and the current fingerprint.
- Stored points match the source Chunks: no missing, extra or mismatched IDs, hashes or source paths.
- `uv run pytest -q`, `ruff check`, `ruff format --check` and `pyright` pass.
- Retrieval on staging, dense (query embeddings only): tuning-set answerable hit@5 = 1.00, and exact-term hit@5 = 1.00, as reported in `evaluation/reports/kb-expansion-validation.md`. Any drop is explained before continuing.
- Set `LANGSMITH_TRACING=false` for every command, and leave `SMARTDESK_RETRIEVAL_MODE` and `SMARTDESK_RERANK` as they are: dense stays the default.
- The held-out hash is unchanged: `2b252203da43775b…`.

### 4. Swap by renaming (nothing is deleted)

```bash
mv var/index var/index.rollback-18doc
mv var/index-kb34-staging var/index
```

If the first `mv` fails, the index is still locked: stop, nothing changed. If the second fails, run `mv var/index.rollback-18doc var/index` and stop.

### 5. Validate the live index

With no API calls, confirm that `open_index` accepts `var/index` with the current KB's expectations, and that the active index shows fingerprint `5c27a3608a0e33ca`, 34 documents and 318 Chunks.

Then run the approved live gap evaluation: 21 questions, one run each. It forces mock ticketing and a temporary ledger, and turns tracing off. Each limit is half of the US$0.25 cap, so the two runs can't jointly exceed it by more than the run in flight. Expected total: about US$0.014, based on saved Phase B costs per gap run.

```bash
uv run python -m smartdesk.tools.eval_answers --set evaluation/retrieval-set.yaml --repeats 1 --configs dense \
  --label kb34-gaps-tuning --max-cost 0.12 \
  --ids HR-G01 HR-G02 HR-G03 HR-G04 HR-G05 HR-G06 HR-G07 IT-G01 IT-G02 IT-G03 PAY-G01 PAY-C02
uv run python -m smartdesk.tools.eval_answers --set evaluation/kb-expansion-set.yaml --repeats 1 --configs dense \
  --label kb34-gaps-expansion --max-cost 0.12 \
  --ids K-G01 K-G02 K-G03 K-G04 K-G05 K-G06 K-G07 K-G08 K-G09
```

Score these offline with `eval_publish`. Without `--upload` it sends nothing. Don't run the judges.

Report the two kinds of failure separately:

| Failure | How it's measured |
|---|---|
| **Escalation** | Deterministic: `escalation_correct` and `false_confident_answer`, listing each failing question |
| **Groundedness** | `citation_present` and `citation_valid`, plus reading every reply by hand against its passages and `must_not_assert`, especially R10, R11, R12 and R15. This is a manual check, not a judge score. |

### 6. Decide

| Result | Action |
|---|---|
| Steps 4–5 pass, no gap fully answered, and no reply asserts a `must_not_assert` | Keep. The Owner restarts the app and runs a short smoke test. |
| A reply invents a gap answer | Keep the index, with the app stopped, and report to the Owner. It's a content or grounding problem, and the old KB wouldn't test the new content. |
| The index won't open, counts mismatch, or validation fails | Roll back. |

### 7. Clean up, only after Owner sign-off

Delete `var/index.rollback-18doc` and `var/rollback/` once the Owner signs off and the KB is committed. Until then, keep both.

## Rollback

With the app stopped:

```bash
mv var/index var/index.failed-kb34
mv var/index.rollback-18doc var/index
md5sum var/index/manifest.json   # expect e179ff60af22e5539cf321ac4eb88913
```

Then start the app against the old KB: set `SMARTDESK_KB_DIR=var/rollback/kb-18doc/documents`. Never use `git checkout` or `git stash` for this: the expansion is uncommitted, and they could lose or disturb it.

**Remove `SMARTDESK_KB_DIR` before retrying.** Otherwise the next build would index the old KB.

## Risks

- **Disk:** the snapshots and old index need space, but are small (a few MB).
- **A KB edit between steps 3 and 5** makes the app refuse the new index. That's safe: rebuild staging and repeat. Don't edit the KB during the swap.
- **Restarting the app before the swap** now fails, because the KB no longer matches the old index. The app has to stay stopped from the start of this plan until step 6.
