"""Building the Application Service from validated configuration."""

from pathlib import Path

import pytest

from smartdesk.app.factory import build_service
from smartdesk.auth import Identity
from smartdesk.config import Settings
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder
from smartdesk.retrieval.index import IndexUnavailableError, build_index

FIXTURES = Path(__file__).parent / "fixtures" / "kb"


def test_offline_configuration_builds_a_working_service() -> None:
    service = build_service(Settings(llm_provider="offline"))
    with service.authenticated(Identity("demo@novatech.example")):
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
        ticketing_provider="mock",
    )


def test_openai_configuration_builds_a_service_without_calling_the_api(tmp_path: Path) -> None:
    index_dir = tmp_path / "index"
    build_index(FIXTURES, index_dir, HashingEmbedder(), "embedding-model-id", ChunkingConfig())

    service = build_service(_openai_settings(index_dir))

    with service.authenticated(Identity("demo@novatech.example")):
        assert service.start_session()
    service.close()


def test_startup_fails_clearly_when_the_index_is_missing(tmp_path: Path) -> None:
    with pytest.raises(IndexUnavailableError) as excinfo:
        build_service(_openai_settings(tmp_path / "missing-index"))

    assert "smartdesk.tools.ingest" in str(excinfo.value)


def test_the_ticketing_mode_is_reported_and_never_switched_silently(tmp_path: Path) -> None:
    from smartdesk.config import ConfigurationError

    index_dir = tmp_path / "index"
    build_index(FIXTURES, index_dir, HashingEmbedder(), "embedding-model-id", ChunkingConfig())

    mock = build_service(_openai_settings(index_dir))
    assert mock.ticketing_mode == "mock"
    mock.close()

    jira = _openai_settings(index_dir).model_copy(update={"ticketing_provider": "jira"})
    with pytest.raises(ConfigurationError) as missing:
        build_service(jira)  # no Jira settings: startup stops instead of using the mock
    assert "SMARTDESK_JIRA_BASE_URL" in str(missing.value)

    assert build_service(Settings(llm_provider="offline")).ticketing_mode == "none"
