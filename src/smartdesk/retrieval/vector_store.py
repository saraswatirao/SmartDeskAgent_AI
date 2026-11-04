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
    chunk: Chunk
    score: float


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
