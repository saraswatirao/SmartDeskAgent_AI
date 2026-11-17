# ADR-0007: Structure-aware chunking, reproducible chunk IDs, Qdrant local mode

- **Status:** Accepted (2026-10-31); vector store accepted after VT-03 validation (2026-11-01); §4 amended by [ADR-0008](0008-bounded-it-and-hr-specialist-agents.md) (2026-11-04)
- **Decision log:** D-21
- **Related:** D-08, D-09 / ADR-0003, D-10, D-12, D-15, D-19

## Context

Rubric A grades chunking strategy *and its justification*, retrieval quality and grounding. Citations (D-08) and the Evaluation Set (D-09) reference chunks, so chunk identity must be stable. The Knowledge Base is ~14–18 structured Markdown documents (60–100 chunks), so the vector store choice is about simplicity, metadata support, a credible production path, and the hybrid-search stretch goal (D-15), not scale.

## Decision

1. **Structure-aware chunking.** Preserve heading and section boundaries; keep each FAQ question and answer together; split long sections at paragraph boundaries. Chunk-size caps and overlap are configurable. Retrieval quality is compared against a **fixed-size baseline** on the labelled Evaluation Set, and the comparison is the documented justification.
2. **Reproducible chunk identity.** Stable chunk IDs built from stable section identifiers and/or content hashes, identical across identical builds, so document changes can't silently invalidate Citations or evaluation references. Metadata per chunk: document ID, section path, title, domain, Category, version, effective date, source reference.
3. **Vector store: Qdrant in persistent local mode, ChromaDB fallback.** Before finalising, verify that the pinned Qdrant client supports the required metadata filtering and retrieval operations. Local mode is a development and capstone deployment choice, **not** equivalent to a production Qdrant server. An adapter boundary is kept for future migration.
4. **Dense top-k baseline.** k is configurable and tuned by evaluation. **No hard domain filters** initially (misrouting risk). Retrieval scores are one signal only; a high score or large score gap does not prove that a passage supports an answer. The ADR-0003 evidence checks remain responsible for deciding support.
   - *Amended by ADR-0008:* a Specialist Agent may **prefer** its Knowledge Base Category (IT or HR). It gets the dense top-k of that Category (a Qdrant payload filter) plus up to two of the best chunks from any Category, re-sorted by score.
   - So a question that crosses domains still finds its other half: this is a preference, not an exclusive domain filter.
   - Without a preference (agents off, or the single answer path), retrieval is the unfiltered dense top-k, as before.
5. **Index lifecycle.** A separate, validated ingestion process: validates KB metadata and document structure; records the embedding model and KB/index versions; startup detects a missing or incompatible index (D-12). The KB source documents are the source of truth; the index is reproducible from them.
6. **Hybrid search (conditional stretch).** Dense + sparse retrieval with reranking only after validating Qdrant local-mode support, and only if evaluation shows improvement over the dense-only baseline. No improvement is claimed without evaluation evidence.

## Validation (VT-03, 2026-11-01)

- **Client:** qdrant-client 1.20.0, persistent local mode, Python 3.12.
- **Verified:** cosine search, payload filtering, counting and persistence across a reopen, now a permanent contract test (`tests/test_qdrant_local_mode.py`). Indexing and search of the real Knowledge Base: 18 approved documents → 163 Chunks with `text-embedding-3-small` (1,536 dimensions); the top-1 result is in the right document for all 12 IK example questions.
- **Knowledge Base expansion (2026-11-04):** 34 approved documents → 318 Chunks, with the same chunking and embedding model. Results: `evaluation/reports/kb-expansion-validation.md`.
- **Operational:** a local-mode index locks its folder. Rebuilding while SmartDesk is running fails safely: the live index is kept and the ingest command reports "Index NOT updated" (verified against the real index).
- **Not verified:** sparse vectors and reranking, needed only for the hybrid-search stretch item (ticket 32).

## Hybrid search evaluation (ticket 32, 2026-11-04)

- **Qdrant:** local mode supports sparse vectors and Query-API RRF fusion. This wasn't used: it needs a re-index and a sparse encoder, and its fused scores would replace the cosine scores the ADR-0003 gate relies on.
- **Built instead:**
  - in-memory BM25 over the indexed Chunks;
  - Reciprocal Rank Fusion with the dense ranking;
  - an optional model reranker.

  Every result keeps its cosine score, and the gate uses the best cosine. Settings: `SMARTDESK_RETRIEVAL_MODE`, `SMARTDESK_RERANK`.
- **Result** (`evaluation/retrieval-set.yaml`, 50 answerable questions; details in ticket 32):

  | Mode | hit@1 | Note |
  |---|---:|---|
  | Dense | 0.88 | hit@5 already 1.00 |
  | Hybrid (RRF) | 0.80 | worse than dense |
  | Reranking (either mode) | 0.94–1.00 | adds about 1 s per search |

  End to end, reranking made some answers worse: the same passages in a different order led the answer model to miss supported answers.
- **Decision:** dense stays the default; hybrid and reranking are implemented and kept off (§6: no improvement claimed without evidence). Revisit with the answer-level Evaluation Set (tickets 21–22).

### Phase B tuning (2026-11-04)

Tuned on the 77-question tuning set only. Full results: `evaluation/reports/ticket-32-phase-b.md`.

- **Tuned hybrid:**
  - dense-anchored fusion: a question with no identifier term gets exactly the dense result;
  - BM25 on the Knowledge Base's identifier terms only, in at most 5 Chunks;
  - keyword weight 0.5 against dense's 1.0, RRF k = 60, depth 20;
  - a keyword match votes only if its cosine reaches the gate and is within 0.10 of the best cosine;
  - passages reach the answer model in cosine order.
- **Result** (77 questions, 3 repeats per configuration; dense is the range over 3 runs):

  | Measure | Dense | Tuned hybrid | Untuned hybrid |
  |---|---:|---:|---:|
  | Exact-term hit@1 (n = 12) | 0.75 | 0.83 | 0.67 |
  | Exact-term MRR@5 | 0.829 | 0.896 | 0.812 |
  | Supported answers (of 195 runs) | 171–174 | 174 | 178 |
  | Gap runs escalated (of 36) | 14–16 | 15 | 9 |
  | Citation precision, document level | 0.961–0.966 | 0.966 | 0.940 |
  | Median turn latency, same batch | 3.34–3.59 s | 3.33 s | 3.60 s |

- **Why answers don't change:** dense already has a relevant passage in the top 5 for every question in the set, so hybrid can only reorder or add a second relevant passage. The answer model sees the same passages on all but two questions.
- **Reranking:** excluded from the held-out test for now. Its end-to-end runs stopped at about 90%, so its results are indicative only. It adds about 1 s per turn.
- **Decision:** dense stays the default. The gate still uses cosine scores in every mode, so ADR-0003's threshold is unaffected. A final decision follows the held-out comparison, after the gap and routing fixes (`evaluation/reports/ticket-32-gap-and-routing-analysis.md`), which are not retrieval changes.
- **ChromaDB fallback:** not needed.

## Pending validation

Exact chunk-size caps and overlap, top-k, and gate thresholds. Local-mode hybrid compatibility is verified; hybrid's value on held-out data is pending (ticket 32, Phase C).

## Consequences

- Citations point to real, stable sections; evaluation labels survive rebuilds.
- Changing the embedding model or chunking requires rebuilding the index and re-running evaluation (D-19).
- Running the evaluation for two chunking strategies costs a little extra embedding usage.

## Alternatives considered

- **Fixed-size chunking only:** simple, but mixes sections and weakens Citations; kept as the comparison baseline.
- **Semantic chunking:** more complex, harder to justify, little gain on well-structured documents.
- **FAISS:** light, but no metadata filtering and no production path.
- **pgvector:** strong, but needs a Postgres server for graders.
