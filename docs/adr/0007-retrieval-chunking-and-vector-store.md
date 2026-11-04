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
- **Operational:** a local-mode index locks its folder. Rebuilding while SmartDesk is running fails safely: the live index is kept and the ingest command reports "Index NOT updated" (verified against the real index).
- **Not verified:** sparse vectors and reranking, needed only for the hybrid-search stretch item (ticket 32).
- **ChromaDB fallback:** not needed.

## Pending validation

Exact chunk-size caps and overlap, top-k, gate thresholds, and local-mode hybrid compatibility.

## Consequences

- Citations point to real, stable sections; evaluation labels survive rebuilds.
- Changing the embedding model or chunking requires rebuilding the index and re-running evaluation (D-19).
- Running the evaluation for two chunking strategies costs a little extra embedding usage.

## Alternatives considered

- **Fixed-size chunking only:** simple, but mixes sections and weakens Citations; kept as the comparison baseline.
- **Semantic chunking:** more complex, harder to justify, little gain on well-structured documents.
- **FAISS:** light, but no metadata filtering and no production path.
- **pgvector:** strong, but needs a Postgres server for graders.
