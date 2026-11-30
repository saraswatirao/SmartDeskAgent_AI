"""Qdrant sparse persistence and BGE ordering, using tiny mocked encoders (no downloads)."""

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from smartdesk.kb.chunking import Chunk
from smartdesk.kb.documents import Category
from smartdesk.retrieval.rerank import BGEReranker
from smartdesk.retrieval.vector_store import QdrantVectorStore, ScoredChunk


def passage(ident, text, category: Category = "IT"):
    return Chunk(
        chunk_id=ident,
        document_id=ident.split("#")[0],
        title="Guide",
        section_path=("Help",),
        domain="IT Support",
        category=category,
        version="1.0",
        effective_date="2026-04-01",
        source_path="guide.md",
        text=text,
        content_hash=ident,
    )


class TinySparse:
    calls = 0

    def __init__(self, **kwargs):
        pass

    def embed(self, documents):
        TinySparse.calls += 1
        for text in documents:
            yield self.encode(text)

    def query_embed(self, query):
        yield self.encode(query)

    @staticmethod
    def encode(text):
        terms = [
            i for i, token in enumerate(("password", "leave", "reset")) if token in text.lower()
        ]
        return SimpleNamespace(indices=np.array(terms, dtype=int), values=np.ones(len(terms)))


def test_qdrant_sparse_persists_filters_and_preserves_dense(tmp_path, monkeypatch):
    import fastembed

    monkeypatch.setattr(
        TinySparse,
        "list_supported_models",
        fastembed.SparseTextEmbedding.list_supported_models,
        raising=False,
    )
    monkeypatch.setattr(fastembed, "SparseTextEmbedding", TinySparse)
    TinySparse.calls = 0
    chunks = [passage("IT-01#reset", "password reset"), passage("HR-01#leave", "leave", "HR")]
    store = QdrantVectorStore(tmp_path / "store")
    try:
        store.create(2)
        store.upsert(chunks, [[1, 0], [0, 1]])
        store.enable_sparse(tmp_path)
        assert store.sparse_search("password", 5)[0][0].chunk_id == "IT-01#reset"
        assert store.sparse_search("password", 5, ["HR"]) == []
        assert store.search([1, 0], 1)[0].score == pytest.approx(1)
    finally:
        store.close()
    reopened = QdrantVectorStore(tmp_path / "store")
    try:
        reopened.enable_sparse(tmp_path)
        assert TinySparse.calls == 1
        assert reopened.sparse_search("leave", 5)[0][0].category == "HR"
    finally:
        reopened.close()


def test_bge_reorders_without_changing_cosine_or_passages(tmp_path, monkeypatch):
    hits = [
        ScoredChunk(passage("IT-01#a", "password"), 0.9),
        ScoredChunk(passage("IT-01#b", "reset password"), 0.8),
    ]
    reranker = BGEReranker(tmp_path)
    monkeypatch.setattr(reranker, "_model", SimpleNamespace(rerank=lambda *a, **kw: iter([-2, 4])))
    ranked = reranker.rerank("reset", hits)
    assert [h.chunk.chunk_id for h in ranked] == ["IT-01#b", "IT-01#a"]
    assert [h.score for h in ranked] == [0.8, 0.9]
    assert [h.rank_score for h in ranked] == [4, -2]
    monkeypatch.setattr(
        reranker, "_model", SimpleNamespace(rerank=lambda *a, **kw: iter([float("nan"), 4]))
    )
    with pytest.raises(ValueError):
        reranker.rerank("reset", hits)


def test_full_query_sparse_fusion_and_relevance_order_reach_caller(tmp_path, monkeypatch):
    from smartdesk.retrieval.index import Retriever

    hits = [
        ScoredChunk(passage(f"IT-01#{i}", f"passage {i}"), score)
        for i, score in enumerate((0.95, 0.9, 0.89))
    ]
    queries = []

    def sparse_search(query, limit, categories):
        queries.append(query)
        return [(h.chunk, 1.0) for h in reversed(hits)]

    store: Any = SimpleNamespace(search=lambda *a, **kw: hits, sparse_search=sparse_search)
    reranker = BGEReranker(tmp_path)
    model = SimpleNamespace(
        rerank=lambda query, texts, **kw: [10 if text == "passage 2" else 0 for text in texts]
    )
    monkeypatch.setattr(reranker, "_model", model)
    embedder: Any = SimpleNamespace(embed=lambda texts: [[1]])
    manifest: Any = SimpleNamespace(chunk_count=3)
    retriever = Retriever(
        store,
        embedder,
        manifest,
        2,
        mode="hybrid",
        reranker=reranker,
        keyword_floor=0.35,
        passage_order="rank",
    )
    retriever._sparse_backend = "qdrant"
    result = retriever.search("ordinary natural language question")
    assert queries == ["ordinary natural language question"]
    assert result[0].chunk.chunk_id == "IT-01#2"
    assert result[0].score == 0.89
    assert result[0].rank_score == 10
