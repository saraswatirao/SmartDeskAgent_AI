"""VT-03: the pinned Qdrant client in persistent local mode supports what retrieval needs.

A contract test of the dependency itself (ADR-0007): cosine search, payload filtering (needed
only for future IT/HR specialisation, D-15), counting, and persistence across a reopen.
"""

from pathlib import Path

from qdrant_client import QdrantClient, models


def test_local_mode_search_filtering_and_persistence(tmp_path: Path) -> None:
    client = QdrantClient(path=str(tmp_path / "store"))
    client.create_collection(
        "kb", vectors_config=models.VectorParams(size=3, distance=models.Distance.COSINE)
    )
    client.upsert(
        "kb",
        points=[
            models.PointStruct(id=1, vector=[1, 0, 0], payload={"domain": "IT Support"}),
            models.PointStruct(id=2, vector=[0.9, 0.1, 0], payload={"domain": "HR Policies"}),
        ],
    )

    hits = client.query_points("kb", query=[1, 0, 0], limit=5).points
    hr_only = models.Filter(
        must=[models.FieldCondition(key="domain", match=models.MatchValue(value="HR Policies"))]
    )
    filtered = client.query_points("kb", query=[1, 0, 0], limit=5, query_filter=hr_only).points
    client.close()

    assert [h.id for h in hits] == [1, 2]
    assert hits[0].score > hits[1].score
    assert [h.id for h in filtered] == [2]

    reopened = QdrantClient(path=str(tmp_path / "store"))
    try:
        assert reopened.count("kb").count == 2
    finally:
        reopened.close()
