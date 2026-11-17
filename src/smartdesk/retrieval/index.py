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
from typing import Literal, Protocol

from pydantic import BaseModel

from smartdesk.kb.chunking import Chunk, ChunkingConfig, chunk_document, chunk_id_problems
from smartdesk.kb.documents import KBValidationError, load_documents
from smartdesk.llm.provider import EmbeddingProvider
from smartdesk.observability.logging import log_event
from smartdesk.retrieval.sparse import BM25Index, reciprocal_rank_fusion
from smartdesk.retrieval.vector_store import QdrantVectorStore, ScoredChunk, merge_by_cosine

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


# Hybrid mode (ticket 32), tuned on the tuning set only: how deep each ranking goes into the
# fusion, the keyword ranking's weight against the dense ranking's 1.0, how far below the best
# cosine a keyword match may be and still get a vote, and how many fused candidates an optional
# reranker chooses from.
FUSION_DEPTH = 20
KEYWORD_WEIGHT = 0.5
KEYWORD_COSINE_MARGIN = 0.10
RERANK_CANDIDATES = 10

RetrievalMode = Literal["dense", "hybrid"]
PassageOrder = Literal["cosine", "rank"]


class Reranker(Protocol):
    def rerank(self, question: str, hits: Sequence[ScoredChunk]) -> list[ScoredChunk]: ...


class Retriever:
    """Top-k retrieval over the index. No hard domain filter (D-21): a specialist agent may
    *prefer* its Categories, and the best chunks from elsewhere are still included.

    - **dense** (default): cosine top-k from the vector store.
    - **hybrid**: the Qdrant sparse backend searches full query terms with FastEmbed BM25.
      The local compatibility backend is identifier-gated: a question with no identifier term (see
      `retrieval.sparse`) gets exactly the dense result. Otherwise the dense ranking and a BM25
      ranking of the identifier terms (weight `KEYWORD_WEIGHT`) are fused with Reciprocal Rank
      Fusion; a keyword match only counts if its cosine reaches `keyword_floor` (the
      confidence threshold) and is within `KEYWORD_COSINE_MARGIN` of the best cosine, so
      keywords can't pull in off-topic passages.
    - **reranker** (optional, either mode): BGE runs locally, or the legacy LLM orders
      the best `RERANK_CANDIDATES`
      candidates of the whole question, once, before the top k is taken.

    Fusion and reranking choose *which* passages are used. With `passage_order="cosine"` (the
    default) the chosen passages are returned in cosine order, the order the answer model sees
    in dense mode; with "rank" they keep the fused (or reranked) order. Either way each keeps
    its cosine `score`, so the confidence threshold (ADR-0003) means the same in every mode. If
    hybrid search or reranking fails, the dense result (or fused order) is used instead.
    """

    def __init__(
        self,
        store: QdrantVectorStore,
        embedder: EmbeddingProvider,
        manifest: IndexManifest,
        top_k: int,
        *,
        mode: RetrievalMode = "dense",
        reranker: Reranker | None = None,
        keyword_floor: float = 0.0,
        passage_order: PassageOrder = "cosine",
    ) -> None:
        self._store = store
        self._embedder = embedder
        self.manifest = manifest
        self._top_k = top_k
        self.mode: RetrievalMode = mode
        self._reranker = reranker
        self._keyword_floor = keyword_floor
        self._passage_order: PassageOrder = passage_order
        self._sparse_backend = "local"
        self._keywords: BM25Index | None = None
        self._owns_store = True

    def variant(
        self,
        mode: RetrievalMode,
        reranker: Reranker | None = None,
        passage_order: PassageOrder = "cosine",
    ) -> "Retriever":
        """The same open index searched another way (for evaluation). Closing the variant
        leaves the index open; close the original."""
        other = Retriever(
            self._store,
            self._embedder,
            self.manifest,
            self._top_k,
            mode=mode,
            reranker=reranker,
            keyword_floor=self._keyword_floor,
            passage_order=passage_order,
        )
        other._sparse_backend = self._sparse_backend
        other._keywords = self._keywords
        other._owns_store = False
        return other

    def search(self, query: str, prefer: Sequence[str] | None = None) -> list[ScoredChunk]:
        """Top-k for one phrasing; with `prefer` (Categories such as ("IT",)), the top-k of
        those Categories plus up to `CROSS_DOMAIN_EXTRAS` chunks from the overall top-k."""
        return self.search_many([query], prefer)

    def search_many(
        self, queries: Sequence[str], prefer: Sequence[str] | None = None
    ) -> list[ScoredChunk]:
        """Top-k for one question searched in several phrasings (the Employee's words and a
        standalone rewrite). Dense: each phrasing's top-k, merged by best cosine. Hybrid and
        reranking: all phrasings are fused first, and the reranker runs once."""
        phrasings = list(dict.fromkeys(q.strip() for q in queries if q.strip()))
        if not phrasings:
            return []
        vectors = self._embedder.embed(phrasings)
        if self.mode == "hybrid" or self._reranker is not None:
            try:
                ranked = self._ranked(phrasings, vectors, prefer)
                if ranked is not None:
                    return ranked
            except Exception as exc:  # an optional enhancement must never break answering
                log_event(
                    "retrieval_fallback", component="hybrid_search", error_type=type(exc).__name__
                )
        return merge_by_cosine([self._dense(vector, prefer) for vector in vectors])

    def _dense(self, vector: list[float], prefer: Sequence[str] | None) -> list[ScoredChunk]:
        if not prefer:
            return self._store.search(vector, self._top_k)
        preferred = self._store.search(vector, self._top_k, categories=prefer)
        seen = {hit.chunk.chunk_id for hit in preferred}
        extras = [
            h for h in self._store.search(vector, self._top_k) if h.chunk.chunk_id not in seen
        ]
        merged = preferred + extras[:CROSS_DOMAIN_EXTRAS]
        return sorted(merged, key=lambda hit: hit.score, reverse=True)

    def _ranked(
        self, phrasings: list[str], vectors: list[list[float]], prefer: Sequence[str] | None
    ) -> list[ScoredChunk] | None:
        """Hybrid and/or reranked retrieval with the same Category preference as `_dense`, or
        None when there's nothing to add to dense retrieval."""
        terms = [[] for _ in phrasings]
        if self.mode == "hybrid":
            terms = (
                [[p] for p in phrasings]
                if self._sparse_backend == "qdrant"
                else [self._keyword_index().identifier_terms(p) for p in phrasings]
            )
        if not any(terms) and self._reranker is None:
            return None  # no identifier terms: exactly the dense result
        pool = RERANK_CANDIDATES if self._reranker else self._top_k
        if prefer:
            preferred = self._candidates(vectors, terms, prefer)
            seen = {hit.chunk.chunk_id for hit in preferred[:pool]}
            overall = self._candidates(vectors, terms, None)[: self._top_k]
            extras = [h for h in overall if h.chunk.chunk_id not in seen][:CROSS_DOMAIN_EXTRAS]
            candidates, limit = preferred[:pool] + extras, self._top_k + len(extras)
        else:
            candidates, limit = self._candidates(vectors, terms, None)[:pool], self._top_k
        chosen = self._chosen(phrasings[0], candidates)[:limit]
        if self._passage_order == "rank":
            return chosen
        return sorted(chosen, key=lambda h: (-h.score, h.chunk.chunk_id))

    def _candidates(
        self,
        vectors: list[list[float]],
        terms: list[list[str]],
        categories: Sequence[str] | None,
    ) -> list[ScoredChunk]:
        """Every Chunk ranked by any phrasing, in fused (RRF) order, with its best cosine."""
        rankings: list[list[str]] = []
        weights: list[float] = []
        best: dict[str, ScoredChunk] = {}
        for vector, query_terms in zip(vectors, terms, strict=True):
            dense = self._store.search(vector, self.manifest.chunk_count, categories=categories)
            cosine = {hit.chunk.chunk_id: hit.score for hit in dense}
            for hit in dense:
                current = best.get(hit.chunk.chunk_id)
                if current is None or hit.score > current.score:
                    best[hit.chunk.chunk_id] = hit
            rankings.append([hit.chunk.chunk_id for hit in dense[:FUSION_DEPTH]])
            weights.append(1.0)
            if query_terms and dense:
                keyword = (
                    self._store.sparse_search(" ".join(query_terms), FUSION_DEPTH, categories)
                    if self._sparse_backend == "qdrant"
                    else self._keyword_index().search(
                        " ".join(query_terms), FUSION_DEPTH, categories
                    )
                )
                floor = max(self._keyword_floor, dense[0].score - KEYWORD_COSINE_MARGIN)
                rankings.append(
                    [
                        chunk.chunk_id
                        for chunk, _ in keyword
                        if cosine.get(chunk.chunk_id, 0.0) >= floor
                    ]
                )
                weights.append(KEYWORD_WEIGHT)
        fused = reciprocal_rank_fusion(rankings, weights)
        hits = [
            ScoredChunk(best[chunk_id].chunk, best[chunk_id].score, rank_score=score)
            for chunk_id, score in fused.items()
        ]
        return sorted(hits, key=lambda h: (-h.order, h.chunk.chunk_id))

    def _chosen(self, question: str, candidates: list[ScoredChunk]) -> list[ScoredChunk]:
        """The candidates in order of preference: reranked once, or the fused order."""
        if self._reranker is not None:
            try:
                return self._reranker.rerank(question, candidates)
            except Exception as exc:  # keep the fused order
                log_event("retrieval_fallback", component="rerank", error_type=type(exc).__name__)
        return candidates

    def _keyword_index(self) -> BM25Index:
        if self._keywords is None:
            self._keywords = BM25Index(self._store.all_chunks())
        return self._keywords

    def prepare_evaluation(self) -> None:
        warmup = getattr(self._reranker, "warmup", None)
        if warmup:
            try:
                warmup()
            except Exception as exc:
                log_event(
                    "retrieval_fallback", component="rerank_warmup", error_type=type(exc).__name__
                )

    def evaluation_stages(self, query: str) -> dict[str, list[ScoredChunk]]:
        """Inspect rankings with one shared embedding; never alter the live retriever."""
        vector = self._embedder.embed([query])[0]
        dense = self._dense(vector, None)
        sparse = (
            self._store.sparse_search(query, self._top_k, None)
            if self._sparse_backend == "qdrant"
            else self._keyword_index().search(query, self._top_k)
        )
        sparse_hits = [ScoredChunk(chunk, 0.0, score) for chunk, score in sparse]
        hybrid = self.variant("hybrid", passage_order="rank")
        fused = hybrid._ranked([query], [vector], None)
        if fused is None:
            fused = dense
        # The diagnostic fusion stage uses the same pool size as reranking.
        if self._reranker is not None:
            terms = (
                [[query]]
                if self._sparse_backend == "qdrant"
                else [self._keyword_index().identifier_terms(query)]
            )
            candidates = hybrid._candidates([vector], terms, None)[:RERANK_CANDIDATES]
            reranked = self._reranker.rerank(query, candidates)[: self._top_k]
        else:
            reranked = None
        final = (
            (reranked if reranked is not None else fused)
            if self.mode == "hybrid"
            else (self._ranked([query], [vector], None) if self._reranker is not None else dense)
        )
        stages = {
            "Dense search": dense,
            "BM25 search": sparse_hits,
            "Combined ranking": fused,
            "Current pipeline": final,
        }
        if reranked is not None:
            stages["Reranking"] = reranked
        return stages

    def close(self) -> None:
        if self._owns_store:
            self._store.close()

    def __enter__(self) -> "Retriever":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def open_index(
    index_dir: Path,
    embedder: EmbeddingProvider,
    expected: IndexExpectations,
    top_k: int,
    *,
    mode: RetrievalMode = "dense",
    sparse_backend: Literal["local", "qdrant"] = "local",
    model_cache_dir: Path = Path("var/models"),
    reranker: Reranker | None = None,
    keyword_floor: float = 0.0,
    passage_order: PassageOrder = "cosine",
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
    try:
        if sparse_backend == "qdrant":
            store.enable_sparse(model_cache_dir)
    except BaseException:
        store.close()
        raise
    retriever = Retriever(
        store,
        embedder,
        manifest,
        top_k,
        mode=mode,
        reranker=reranker,
        keyword_floor=keyword_floor,
        passage_order=passage_order,
    )

    retriever._sparse_backend = sparse_backend
    return retriever
