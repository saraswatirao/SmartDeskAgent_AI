# 14: Ingestion and dense retrieval

**Priority:** P0 · **Spec:** AC-H5, AC-H6, AC-H8, AC-G8 (startup part) · **Decisions:** D-21, ADR-0007, VT-03

**What to build:** The Owner runs a validated ingestion command over Knowledge Base documents (fixture documents for now; the approved KB is indexed in ticket 22). It chunks them along their structure with reproducible chunk IDs and writes a versioned Qdrant local-mode index. SmartDesk refuses to start on a missing or incompatible index, and a retriever returns the top-k Chunks with full metadata.

**Blocked by:** 01, 05

**Status:** ready-for-agent

- [ ] Ingestion validates required metadata, unique document IDs and non-empty sections; documents not marked `approved` are excluded from the index
- [ ] Structure-aware chunking: heading and section boundaries preserved, FAQ question and answer kept together, long sections split at paragraphs; size cap and overlap configurable
- [ ] Identical inputs produce identical chunk IDs; each Chunk carries document ID, section path, title, domain, Category, version, effective date and source reference
- [ ] The pinned Qdrant client in persistent local mode supports the required filtering and retrieval (VT-03), behind a vector-store adapter; if it doesn't, ChromaDB is used and recorded
- [ ] The index records the KB version and embedding model; startup fails clearly on a missing or incompatible index
- [ ] Dense top-k retrieval with configurable k and no hard domain filter
- [ ] CI tests use a fake embedding provider; a real-embedding smoke run is done on demand
