"""Vector-store adapter over Qdrant in persistent local mode (ADR-0007, VT-03).

Local mode is a development and capstone deployment choice, not equivalent to a Qdrant server.
Keeping Qdrant behind this small adapter preserves a migration path (server mode, or the
ChromaDB fallback). A local-mode store locks its folder, so only one process can open it.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from qdrant_client import QdrantClient, models

from smartdesk.kb.chunking import Chunk

COLLECTION = "knowledge_base"


@dataclass(frozen=True)
class ScoredChunk:
    """A retrieved Chunk. `score` is always its cosine similarity to the query, the value the
    confidence threshold is calibrated on (ADR-0003). `rank_score`, set by hybrid fusion or
    reranking, only orders results and is on a different scale."""

    chunk: Chunk
    score: float
    rank_score: float | None = None

    @property
    def order(self) -> float:
        """What results are sorted by: the rank score when there is one, else the cosine."""
        return self.score if self.rank_score is None else self.rank_score


def merge_by_cosine(results: Sequence[Sequence[ScoredChunk]]) -> list[ScoredChunk]:
    """Several phrasings' results merged the dense way: each Chunk once with its best cosine,
    best first, capped at the largest result's size."""
    best: dict[str, ScoredChunk] = {}
    for hits in results:
        for hit in hits:
            current = best.get(hit.chunk.chunk_id)
            if current is None or hit.score > current.score:
                best[hit.chunk.chunk_id] = hit
    top_k = max((len(hits) for hits in results), default=0)
    return sorted(best.values(), key=lambda h: h.score, reverse=True)[:top_k]


def _point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"smartdesk:{chunk_id}"))


class QdrantVectorStore:
    def __init__(self, path: Path) -> None:
        self._client = QdrantClient(path=str(path))

    def create(self, dimension: int) -> None:
        self._client.create_collection(
            COLLECTION,
            vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE),
        )

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        points = [
            models.PointStruct(
                id=_point_id(chunk.chunk_id),
                vector=list(vector),
                payload=chunk.model_dump(mode="json"),
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        self._client.upsert(COLLECTION, points=points)

    def exists(self) -> bool:
        return self._client.collection_exists(COLLECTION)

    def count(self) -> int:
        return self._client.count(COLLECTION).count

    def all_chunks(self) -> list[Chunk]:
        """Every stored Chunk, for building the keyword index (hybrid retrieval)."""
        chunks: list[Chunk] = []
        offset = None
        while True:
            points, offset = self._client.scroll(
                COLLECTION, limit=256, offset=offset, with_payload=True, with_vectors=False
            )
            chunks.extend(Chunk.model_validate(point.payload) for point in points)
            if offset is None:
                return sorted(chunks, key=lambda c: c.chunk_id)

    def search(
        self, vector: Sequence[float], top_k: int, categories: Sequence[str] | None = None
    ) -> list[ScoredChunk]:
        """Top-k by cosine similarity, optionally only chunks of these Categories (IT, HR)."""
        condition = (
            models.Filter(
                must=[
                    models.FieldCondition(
                        key="category", match=models.MatchAny(any=list(categories))
                    )
                ]
            )
            if categories
            else None
        )
        hits = self._client.query_points(
            COLLECTION, query=list(vector), limit=top_k, query_filter=condition, with_payload=True
        ).points
        return [ScoredChunk(Chunk.model_validate(hit.payload), hit.score) for hit in hits]

    def close(self) -> None:
        self._client.close()

    def enable_sparse(self, cache_dir: Path) -> None:
        """Build a versioned BM25 collection beside dense vectors; never replace the dense index.

        Qdrant local mode cannot add sparse fields to an existing collection. A separate,
        content-addressed collection allows reuse of paid dense vectors and crash-safe retries.
        """
        import hashlib

        from fastembed import SparseTextEmbedding

        chunks = self.all_chunks()
        digest = hashlib.sha256(
            b"Qdrant/bm25:fastembed-0.8:english:default\n"
            + "\n".join(c.chunk_id + ":" + c.content_hash for c in chunks).encode()
        ).hexdigest()[:16]
        self._sparse_collection = f"knowledge_base_bm25_{digest}"
        self._sparse_encoder = SparseTextEmbedding(
            model_name="Qdrant/bm25",
            cache_dir=str(cache_dir),
        )
        name = self._sparse_collection
        if not self._client.collection_exists(name):
            self._client.create_collection(
                name,
                vectors_config={},
                sparse_vectors_config={
                    "bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
            )
        if self._client.count(name).count == len(chunks):
            return
        vectors = list(self._sparse_encoder.embed([c.text for c in chunks]))
        if len(vectors) != len(chunks):
            raise ValueError("Incomplete BM25 encoding")
        self._client.upsert(
            name,
            points=[
                models.PointStruct(
                    id=_point_id(c.chunk_id),
                    payload=c.model_dump(mode="json"),
                    vector={
                        "bm25": models.SparseVector(
                            indices=v.indices.tolist(), values=v.values.tolist()
                        )
                    },
                )
                for c, v in zip(chunks, vectors, strict=True)
            ],
        )

    def sparse_search(
        self, query: str, limit: int, categories: Sequence[str] | None = None
    ) -> list[tuple[Chunk, float]]:
        encoded = next(iter(self._sparse_encoder.query_embed(query)))
        if not len(encoded.indices):
            return []
        condition = (
            models.Filter(
                must=[
                    models.FieldCondition(
                        key="category", match=models.MatchAny(any=list(categories))
                    )
                ]
            )
            if categories
            else None
        )
        points = self._client.query_points(
            self._sparse_collection,
            using="bm25",
            query=models.SparseVector(
                indices=encoded.indices.tolist(), values=encoded.values.tolist()
            ),
            limit=limit,
            query_filter=condition,
            with_payload=True,
        ).points
        return [(Chunk.model_validate(p.payload), p.score) for p in points]
