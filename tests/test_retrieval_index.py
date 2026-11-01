"""Index build, safe replacement, startup compatibility checks and dense retrieval.

Ticket 14, seam 4, ADR-0007. Uses the deterministic hashing embedder, so no real embedding API
is called. Retrievers are always closed, because a local-mode index locks its folder.
"""

import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder
from smartdesk.retrieval.index import (
    IndexReplacementError,
    IndexUnavailableError,
    Retriever,
    build_index,
    expectations_for,
    open_index,
)

FIXTURES = Path(__file__).parent / "fixtures" / "kb"
MODEL = "hashing-test"
CONFIG = ChunkingConfig()


def build(docs: Path, index_dir: Path, config: ChunkingConfig = CONFIG) -> None:
    build_index(docs, index_dir, HashingEmbedder(), MODEL, config)


@pytest.fixture
def index_dir(tmp_path: Path) -> Path:
    build(FIXTURES, tmp_path / "index")
    return tmp_path / "index"


@pytest.fixture
def opened() -> Iterator[Callable[..., Retriever]]:
    """Open retrievers through this fixture so they're always closed afterwards."""
    retrievers: list[Retriever] = []

    def _open(
        index_dir: Path,
        *,
        docs: Path = FIXTURES,
        model: str = MODEL,
        config: ChunkingConfig = CONFIG,
        top_k: int = 3,
    ) -> Retriever:
        expected = expectations_for(docs, model, config)
        retriever = open_index(index_dir, HashingEmbedder(), expected, top_k)
        retrievers.append(retriever)
        return retriever

    yield _open
    for retriever in retrievers:
        retriever.close()


def copy_fixtures(tmp_path: Path) -> Path:
    docs = tmp_path / "kb"
    shutil.copytree(FIXTURES, docs)
    return docs


def test_build_reports_what_was_indexed(tmp_path: Path) -> None:
    manifest = build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), MODEL, CONFIG)

    assert manifest.embedding_model == MODEL
    assert manifest.documents == {"FX-HR-01": "1.0", "FX-IT-01": "1.0"}  # draft excluded
    assert manifest.chunk_count == 9
    assert manifest.domain_chunk_counts == {"HR Policies": 4, "IT Support": 5}
    assert manifest.dimension == HashingEmbedder().dimension


def test_search_returns_the_most_relevant_chunks_with_metadata(
    index_dir: Path, opened: Callable[..., Retriever]
) -> None:
    results = opened(index_dir).search("how do I reset my password")

    assert len(results) == 3
    assert results[0].chunk.chunk_id == "FX-IT-01#resetting-your-password"
    assert results[0].score >= results[1].score >= results[2].score
    assert results[0].chunk.source_path == "it-support/FX-IT-01-passwords.md"


def test_top_k_is_configurable(index_dir: Path, opened: Callable[..., Retriever]) -> None:
    assert len(opened(index_dir, top_k=1).search("sick leave")) == 1


def test_no_domain_filter_is_applied(index_dir: Path, opened: Callable[..., Retriever]) -> None:
    domains = {r.chunk.domain for r in opened(index_dir, top_k=9).search("leave password")}

    assert domains == {"IT Support", "HR Policies"}


def test_draft_documents_are_never_searchable(
    index_dir: Path, opened: Callable[..., Retriever]
) -> None:
    results = opened(index_dir, top_k=9).search("parking pass")

    assert all(r.chunk.document_id != "FX-HR-02" for r in results)


def test_a_missing_index_fails_clearly(tmp_path: Path, opened: Callable[..., Retriever]) -> None:
    with pytest.raises(IndexUnavailableError) as excinfo:
        opened(tmp_path / "nothing-here")

    assert "smartdesk.tools.ingest" in str(excinfo.value)


def test_an_index_built_with_another_embedding_model_is_rejected(
    index_dir: Path, opened: Callable[..., Retriever]
) -> None:
    with pytest.raises(IndexUnavailableError) as excinfo:
        opened(index_dir, model="a-different-model")

    assert "embedding model" in str(excinfo.value)


def test_a_stale_index_is_rejected_after_the_knowledge_base_changes(
    tmp_path: Path, opened: Callable[..., Retriever]
) -> None:
    docs = copy_fixtures(tmp_path)
    build(docs, tmp_path / "index")
    leave = docs / "hr-policies" / "FX-HR-01-leave.md"
    leave.write_text(leave.read_text("utf-8").replace("eight days", "ten days"), "utf-8")

    with pytest.raises(IndexUnavailableError) as excinfo:
        opened(tmp_path / "index", docs=docs)

    assert "Knowledge Base changed" in str(excinfo.value)


def test_an_index_built_with_other_chunking_settings_is_rejected(
    index_dir: Path, opened: Callable[..., Retriever]
) -> None:
    with pytest.raises(IndexUnavailableError) as excinfo:
        opened(index_dir, config=ChunkingConfig(max_chars=400))

    assert "chunking settings" in str(excinfo.value)


def test_an_interrupted_build_is_detected(
    index_dir: Path, opened: Callable[..., Retriever]
) -> None:
    (index_dir / "manifest.json").unlink()

    with pytest.raises(IndexUnavailableError):
        opened(index_dir)


def test_rebuilding_replaces_the_previous_index(
    tmp_path: Path, opened: Callable[..., Retriever]
) -> None:
    build(FIXTURES, tmp_path / "index")
    build(FIXTURES, tmp_path / "index")

    assert len(opened(tmp_path / "index", top_k=50).search("leave")) == 9
    assert not list(tmp_path.glob(".index.*"))  # no leftover building/previous folders


def test_failing_to_move_the_old_index_aside_keeps_it_working(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opened: Callable[..., Retriever]
) -> None:
    build(FIXTURES, tmp_path / "index")
    original_rename = Path.rename

    def locked(self: Path, target: Path) -> Path:
        if self.name == "index":
            raise PermissionError("index folder is in use")
        return original_rename(self, target)

    monkeypatch.setattr(Path, "rename", locked)
    with pytest.raises(IndexReplacementError) as excinfo:
        build(FIXTURES, tmp_path / "index")
    monkeypatch.undo()

    assert "previous index is unchanged" in str(excinfo.value)
    assert len(opened(tmp_path / "index").search("password")) == 3


def test_failing_to_install_the_new_index_restores_the_previous_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opened: Callable[..., Retriever]
) -> None:
    build(FIXTURES, tmp_path / "index")
    original_rename = Path.rename

    def failing_install(self: Path, target: Path) -> Path:
        if self.name == ".index.building":
            raise PermissionError("cannot install")
        return original_rename(self, target)

    monkeypatch.setattr(Path, "rename", failing_install)
    with pytest.raises(IndexReplacementError) as excinfo:
        build(FIXTURES, tmp_path / "index")
    monkeypatch.undo()

    assert "previous index was restored" in str(excinfo.value)
    assert len(opened(tmp_path / "index").search("password")) == 3


def test_an_empty_knowledge_base_is_a_clear_error(tmp_path: Path) -> None:
    (tmp_path / "empty-kb").mkdir()

    with pytest.raises(Exception, match="no approved documents"):
        build(tmp_path / "empty-kb", tmp_path / "index")
    assert not (tmp_path / "index").exists()
