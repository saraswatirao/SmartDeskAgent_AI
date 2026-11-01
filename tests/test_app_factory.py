"""Building the Application Service from validated configuration."""

from smartdesk.app.factory import build_service
from smartdesk.config import Settings


def test_offline_configuration_builds_a_working_service() -> None:
    service = build_service(Settings(llm_provider="offline"))
    session_id = service.start_session()

    reply = service.send_message(session_id, "Hello")

    assert "offline development mode" in reply.text
