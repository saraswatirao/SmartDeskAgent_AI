"""Building the Application Service from validated configuration."""

from smartdesk.app.factory import build_service
from smartdesk.config import Settings


def test_offline_configuration_builds_a_working_service() -> None:
    service = build_service(Settings(llm_provider="offline"))
    session_id = service.start_session()

    reply = service.send_message(session_id, "Hello")

    assert "offline development mode" in reply.text


def test_openai_configuration_builds_a_service_without_calling_the_api() -> None:
    settings = Settings(
        llm_provider="openai",
        openai_api_key="sk-test-do-not-print-0123456789",  # type: ignore[arg-type]
        chat_model="chat-model-id",
        embedding_model="embedding-model-id",
    )

    service = build_service(settings)

    assert service.start_session()
