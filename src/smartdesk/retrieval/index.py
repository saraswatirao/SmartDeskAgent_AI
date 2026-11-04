"""Building the retrieval index and opening it safely at startup (D-21, ADR-0007, AC-H8).

The Knowledge Base source documents are the source of truth; the index is always rebuilt from
them.

**Building** writes a complete new index into a temporary sibling folder and verifies it before
touching the live one. **Replacing** moves the live index aside, moves the new one into place,
and only then deletes the old one. If either move fails (for example because SmartDesk is
running and holds the index lock), the previous index is kept or restored and
`IndexReplacementError` is raised; success is never reported for an incomplete replacement.

**Opening** checks that the index exists, is complete, was built with the configured embedding
model, and still matches the current Knowledge Base and chunking settings.
"""

import hashlib
import json
import shutil
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from smartdesk.kb.chunking import Chunk, ChunkingConfig, chunk_document, chunk_id_problems
from smartdesk.kb.documents import KBValidationError, load_documents
from smartdesk.llm.provider import EmbeddingProvider
from smartdesk.retrieval.vector_store import QdrantVectorStore, ScoredChunk

MANIFEST = "manifest.json"
STORE = "qdrant"
SCHEMA_VERSION = 2  # bump whenever the stored Chunk payload changes
EMBED_BATCH = 64
INGEST_HINT = "Run `uv run python -m smartdesk.tools.ingest` to build it."


class IndexManifest(BaseModel):
    schema_version: int = SCHEMA_VERSION
    embedding_model: str
    dimension: int
    chunk_count: int
    kb_fingerprint: str  # changes whenever any indexed Chunk's ID or text changes
    documents: dict[str, str]  # document_id -> version
    domain_chunk_counts: dict[str, int]
    max_chars: int
    overlap_paragraphs: int
    built_at: str


@dataclass(frozen=True)
class IndexExpectations:
    """What a usable index must match: the configured model and the current Knowledge Base."""

    embedding_model: str
    kb_fingerprint: str
    chunking: ChunkingConfig


class IndexUnavailableError(Exception):
    """The retrieval index is missing, incomplete, stale or incompatible with the configuration."""


class IndexReplacementError(Exception):
    """A new index was built but could not replace the live one; the message says what's live."""


def _fingerprint(chunks: list[Chunk]) -> str:
    digest = hashlib.sha256()
    for chunk in sorted(chunks, key=lambda c: c.chunk_id):
        digest.update(f"{chunk.chunk_id}\0{chunk.content_hash}\n".encode())
    return digest.hexdigest()[:16]


def load_chunks(docs_dir: Path, config: ChunkingConfig) -> tuple[list[str], list[Chunk]]:
    """Validate the Knowledge Base and chunk it. Returns (approved document IDs, Chunks)."""
    documents = load_documents(docs_dir)
    chunks = [chunk for document in documents for chunk in chunk_document(document, config)]
    if not chunks:
        raise KBValidationError([f"no approved documents found in {docs_dir}"])
    if problems := chunk_id_problems(chunks):
        raise KBValidationError(problems)
    return [d.metadata.document_id for d in documents], chunks


def expectations_for(
    docs_dir: Path, embedding_model: str, config: ChunkingConfig
) -> IndexExpectations:
    """Compute what the index should contain right now (no embedding calls)."""
    _, chunks = load_chunks(docs_dir, config)
    return IndexExpectations(embedding_model, _fingerprint(chunks), config)


def _sibling(index_dir: Path, suffix: str) -> Path:
    return index_dir.parent / f".{index_dir.name}.{suffix}"


def _resolve(index_dir: Path) -> Path:
    resolved = index_dir.resolve()
    if resolved.parent == resolved:
        raise ValueError(f"The index folder can't be a filesystem root: {index_dir}")
    return resolved


def _replace(index_dir: Path, building: Path) -> None:
    previous = _sibling(index_dir, "previous")
    shutil.rmtree(previous, ignore_errors=True)
    if index_dir.exists():
        try:
            index_dir.rename(previous)
        except OSError:
            shutil.rmtree(building, ignore_errors=True)
            raise IndexReplacementError(
                f"Couldn't move the current index at {index_dir} aside (is SmartDesk running?). "
                "The previous index is unchanged."
            ) from None
    try:
        building.rename(index_dir)
    except OSError:
        if previous.exists():
            try:
                previous.rename(index_dir)
            except OSError:
                raise IndexReplacementError(
                    "Couldn't install the new index, and couldn't restore the previous one. "
                    f"The previous index is preserved at {previous}; the new one at {building}."
                ) from None
            raise IndexReplacementError(
                "Couldn't install the new index. The previous index was restored."
            ) from None
        raise IndexReplacementError(
            f"Couldn't install the new index; it is preserved at {building}."
        ) from None
    shutil.rmtree(previous, ignore_errors=True)


def build_index(
    docs_dir: Path,
    index_dir: Path,
    embedder: EmbeddingProvider,
    embedding_model: str,
    config: ChunkingConfig,
) -> IndexManifest:
    """Validate the Knowledge Base, embed every approved Chunk, verify, then replace the index."""
    index_dir = _resolve(index_dir)
    document_ids, chunks = load_chunks(docs_dir, config)
    versions = {c.document_id: c.version for c in chunks}
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), EMBED_BATCH):
        vectors.extend(embedder.embed([c.text for c in chunks[start : start + EMBED_BATCH]]))

    building = _sibling(index_dir, "building")
    shutil.rmtree(building, ignore_errors=True)
    building.mkdir(parents=True)
    store = QdrantVectorStore(building / STORE)
    try:
        store.create(len(vectors[0]))
        store.upsert(chunks, vectors)
        complete = store.count() == len(chunks)
    finally:
        store.close()
    if not complete:
        shutil.rmtree(building, ignore_errors=True)
        raise IndexReplacementError("The new index is incomplete; the previous index is unchanged.")

    manifest = IndexManifest(
        embedding_model=embedding_model,
        dimension=len(vectors[0]),
        chunk_count=len(chunks),
        kb_fingerprint=_fingerprint(chunks),
        documents={doc_id: versions[doc_id] for doc_id in document_ids},
        domain_chunk_counts=dict(Counter(c.domain for c in chunks)),
        max_chars=config.max_chars,
        overlap_paragraphs=config.overlap_paragraphs,
        built_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    (building / MANIFEST).write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    _replace(index_dir, building)
    return manifest


# With a preferred Category, a few of the best chunks from anywhere are kept as well, so a
# question that crosses domains still finds its other half (D-21: no hard domain filters).
CROSS_DOMAIN_EXTRAS = 2


class Retriever:
    """Dense top-k retrieval over the index. No hard domain filter (D-21): a specialist agent
    may *prefer* its Categories, and the best chunks from elsewhere are still included."""

    def __init__(
        self,
        store: QdrantVectorStore,
        embedder: EmbeddingProvider,
        manifest: IndexManifest,
        top_k: int,
    ) -> None:
        self._store = store
        self._embedder = embedder
        self.manifest = manifest
        self._top_k = top_k

    def search(self, query: str, prefer: Sequence[str] | None = None) -> list[ScoredChunk]:
        """Top-k for the query; with `prefer` (Categories such as ("IT",)), the top-k of those
        Categories plus up to `CROSS_DOMAIN_EXTRAS` better-matching chunks from elsewhere."""
        vector = self._embedder.embed([query])[0]
        if not prefer:
            return self._store.search(vector, self._top_k)
        preferred = self._store.search(vector, self._top_k, categories=prefer)
        seen = {hit.chunk.chunk_id for hit in preferred}
        extras = [
            h for h in self._store.search(vector, self._top_k) if h.chunk.chunk_id not in seen
        ]
        merged = preferred + extras[:CROSS_DOMAIN_EXTRAS]
        return sorted(merged, key=lambda hit: hit.score, reverse=True)

    def close(self) -> None:
        self._store.close()

    def __enter__(self) -> "Retriever":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def open_index(
    index_dir: Path, embedder: EmbeddingProvider, expected: IndexExpectations, top_k: int
) -> Retriever:
    """Open the index for retrieval, or raise `IndexUnavailableError` explaining why not."""
    index_dir = _resolve(index_dir)
    manifest_path = index_dir / MANIFEST
    if not manifest_path.is_file():
        raise IndexUnavailableError(
            f"No complete retrieval index found at {index_dir}. {INGEST_HINT}"
        )
    try:
        manifest = IndexManifest.model_validate(json.loads(manifest_path.read_text("utf-8")))
    except ValueError:
        raise IndexUnavailableError(f"The index manifest is unreadable. {INGEST_HINT}") from None
    if manifest.schema_version != SCHEMA_VERSION:
        raise IndexUnavailableError(f"The index uses an old format. {INGEST_HINT}")
    if manifest.embedding_model != expected.embedding_model:
        raise IndexUnavailableError(
            f"The index was built with embedding model '{manifest.embedding_model}', but "
            f"'{expected.embedding_model}' is configured. Rebuild it: {INGEST_HINT}"
        )
    if (manifest.max_chars, manifest.overlap_paragraphs) != (
        expected.chunking.max_chars,
        expected.chunking.overlap_paragraphs,
    ):
        raise IndexUnavailableError(
            f"The chunking settings changed since the index was built. Rebuild it: {INGEST_HINT}"
        )
    if manifest.kb_fingerprint != expected.kb_fingerprint:
        raise IndexUnavailableError(
            "The Knowledge Base changed since the index was built (documents added, removed, "
            f"approved or edited). Rebuild it: {INGEST_HINT}"
        )
    store = QdrantVectorStore(index_dir / STORE)
    if not store.exists() or store.count() != manifest.chunk_count:
        store.close()
        raise IndexUnavailableError(f"The index is incomplete. {INGEST_HINT}")
    return Retriever(store, embedder, manifest, top_k)
