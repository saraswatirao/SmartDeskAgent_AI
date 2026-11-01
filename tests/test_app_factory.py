"""Building the Application Service from validated configuration."""

from pathlib import Path

import pytest

from smartdesk.app.factory import build_service
from smartdesk.config import Settings
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder
from smartdesk.retrieval.index import IndexUnavailableError, build_index

FIXTURES = Path(__file__).parent / "fixtures" / "kb"


def test_offline_configuration_builds_a_working_service() -> None:
    service = build_service(Settings(llm_provider="offline"))
    session_id = service.start_session()

    reply = service.send_message(session_id, "Hello")

    assert "offline development mode" in reply.text


def _openai_settings(index_dir: Path) -> Settings:
    return Settings(
        kb_dir=FIXTURES,
        llm_provider="openai",
        openai_api_key="sk-test-do-not-print-0123456789",  # type: ignore[arg-type]
        chat_model="chat-model-id",
        embedding_model="embedding-model-id",
        index_dir=index_dir,
    )


def test_openai_configuration_builds_a_service_without_calling_the_api(tmp_path: Path) -> None:
    index_dir = tmp_path / "index"
    build_index(FIXTURES, index_dir, HashingEmbedder(), "embedding-model-id", ChunkingConfig())

    service = build_service(_openai_settings(index_dir))

    assert service.start_session()
    assert service.retriever is not None
    service.retriever.close()


def test_startup_fails_clearly_when_the_index_is_missing(tmp_path: Path) -> None:
    with pytest.raises(IndexUnavailableError) as excinfo:
        build_service(_openai_settings(tmp_path / "missing-index"))

    assert "smartdesk.tools.ingest" in str(excinfo.value)
