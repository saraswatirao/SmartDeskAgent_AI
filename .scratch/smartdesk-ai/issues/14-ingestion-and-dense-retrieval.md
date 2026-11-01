# 14: Ingestion and dense retrieval

**Priority:** P0 · **Spec:** AC-H5, AC-H6, AC-H8, AC-G8 (startup part) · **Decisions:** D-21, ADR-0007, VT-03

**What to build:** The Owner runs a validated ingestion command over Knowledge Base documents (fixture documents for now; the approved KB is indexed in ticket 22). It chunks them along their structure with reproducible chunk IDs and writes a versioned Qdrant local-mode index. SmartDesk refuses to start on a missing or incompatible index, and a retriever returns the top-k Chunks with full metadata.

**Blocked by:** 01, 05

**Status:** done (2026-11-01, approved by Owner)

- [x] Ingestion validates required metadata, unique document IDs and non-empty sections; documents not marked `approved` are excluded from the index
- [x] Structure-aware chunking: heading and section boundaries preserved, FAQ question and answer kept together, long sections split at paragraphs; size cap and overlap configurable
- [x] Identical inputs produce identical chunk IDs; each Chunk carries document ID, section path, title, domain, Category, version, effective date and source reference
- [x] The pinned Qdrant client in persistent local mode supports the required filtering and retrieval (VT-03), behind a vector-store adapter; if it doesn't, ChromaDB is used and recorded
- [x] The index records the KB version and embedding model; startup fails clearly on a missing or incompatible index
- [x] Dense top-k retrieval with configurable k and no hard domain filter
- [x] CI tests use a fake embedding provider; a real-embedding smoke run is done on demand

## Comments

**2026-11-01, implemented.** `kb/documents.py` (front-matter and structure validation, all problems reported together, approved-only), `kb/chunking.py` (purpose paragraph, sections, one Chunk per FAQ entry, paragraph-boundary splitting with overlap, context header, slug-based reproducible IDs + content hash), `retrieval/vector_store.py` (Qdrant local-mode adapter), `retrieval/index.py` (build into a temporary folder and swap when complete, manifest written last with embedding model, dimension, KB fingerprint, per-domain counts; `open_index` rejects missing, incomplete or incompatible indexes), `tools/ingest.py` (`--query` for a test search), `HashingEmbedder` for CI, startup check in the factory and UI. 68 tests pass; Ruff, format and Pyright clean.

**VT-03 (Qdrant 1.20.0, persistent local mode):** cosine search, payload filtering, count and persistence across reopen verified. Sparse vectors were not checked; they're needed only for the hybrid stretch item (32).

**Real-embedding smoke run (on demand):** 18 approved documents → 163 Chunks (HR 74, IT 40, Onboarding 26, Payroll 23), text-embedding-3-small, 1,536 dimensions. Top-1 for the 12 IK example questions: right document 12/12, exact section 10/12 (WFH → HR-02 purpose; payday → PAY-01 cut-off). Two gap questions scored 0.26–0.30 against 0.43–0.73 for answerable ones (encouraging for the gate; calibration is ticket 22).

**2026-11-01, review fixes applied (Owner approved fixes 1-8).** Duplicate and empty chunk IDs are rejected at ingestion. Startup rejects a stale index (KB fingerprint or chunking settings differ) as well as a missing, incomplete or other-model index. Replacement is safe: the new index is verified, the old one is moved aside, the new one is installed, and the old one is deleted last; failures keep or restore the previous index, and the command reports "Index NOT updated" with no success summary. An empty KB is a clear error; `ingest --query` handles index errors. VT-03 contract test added; ADR-0007 and VT-03 updated after validation passed. `effective_date` is validated as an ISO date and `version` must be quoted. `Chunk.source` is renamed to `source_path`. Oversized paragraphs are documented and tested (kept whole, never truncated). Offline mode is documented as having no retrieval. Index format version bumped to 2 (payload changed), and the old index was rejected as expected.

**Validation:** 80 tests, Ruff, format and Pyright clean. Real index rebuilt with the identical fingerprint 24accf5aa6585906 (163 Chunks). IK top-1 document 12/12, exact section 10/12; the exact section is in the top 5 for the other 2. Ingest while the index was held open: exit 1, live index intact and searchable. Awaiting Owner review.
