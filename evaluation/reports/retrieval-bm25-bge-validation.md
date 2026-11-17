# BM25 + BGE implementation validation

Validated 2026-11-13. No paid OpenAI calls or Jira operations were made.

Configured application pipeline: OpenAI dense vectors + FastEmbed Qdrant/bm25 sparse
vectors in a content-addressed Qdrant collection + weighted RRF + local
BAAI/bge-reranker-base + relevance-ordered passages. Dense cosine scores remain the
confidence-gate scores; citation validation and answer coverage logic are unchanged.

- 78 offline/mocked regression tests passed across retrieval indexing, hybrid fusion,
  sparse persistence/filtering, BGE ordering, factory wiring, conditional policy coverage,
  partial/missing answers and Answer Quality execution isolation.
- Real FastEmbed BM25 and BGE weights downloaded and exercised on CPU.
- A real local Qdrant two-passage smoke test stored/searched BM25 sparse vectors,
  ranked a password-reset passage above an unrelated leave passage using BGE, and
  preserved the original dense cosine score. Dense vectors in this smoke test were fixed
  test vectors; it was not a live OpenAI retrieval-quality benchmark.
- Lint and production-code type checks passed.

These checks validate implementation and compatibility, not improved retrieval recall,
faithfulness, or correctness on the production KB. The paid dense/hybrid comparison and
60-question generation/judging run have not been executed. Use the application's explicit
approval controls before starting paid evaluation. Existing saved scores describe their
original pipeline and are not silently rescored or relabelled.

Restart Streamlit after the configuration changes. The first opening of the verified
production index creates or reuses the matching BM25 collection without regenerating dense
embeddings. A missing/stale dense manifest still requires the usual ingestion process.
