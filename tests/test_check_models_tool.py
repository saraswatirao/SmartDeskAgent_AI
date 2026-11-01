"""The on-demand model access check never prints the API key (ticket 05, D-16)."""

import httpx2
import pytest

from smartdesk.llm.openai_client import OpenAIModelClient
from smartdesk.tools import check_models

KEY = "sk-test-do-not-print-0123456789"


def _client_with(status: int, body: dict) -> OpenAIModelClient:
    return OpenAIModelClient(
        api_key=KEY,
        timeout_seconds=5.0,
        transport=httpx2.MockTransport(lambda request: httpx2.Response(status, json=body)),
    )


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("SMARTDESK_CHAT_MODEL", "chat-model-id")
    monkeypatch.delenv("SMARTDESK_FALLBACK_MODEL", raising=False)
    monkeypatch.delenv("SMARTDESK_EMBEDDING_MODEL", raising=False)
    return monkeypatch


def test_listing_reports_configured_model_visibility_without_the_key(
    env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    body = {
        "object": "list",
        "data": [
            {"id": "chat-model-id", "object": "model", "created": 0, "owned_by": "x"},
            {"id": "some-embedding-model", "object": "model", "created": 0, "owned_by": "x"},
        ],
    }
    env.setattr(check_models, "build_openai_client", lambda *a: _client_with(200, body))

    exit_code = check_models.main([], env_file=None)

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "SMARTDESK_CHAT_MODEL = chat-model-id  [available]" in out
    assert "SMARTDESK_EMBEDDING_MODEL = -  [not set]" in out
    assert KEY not in out


def test_rejected_key_is_reported_without_echoing_it(
    env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    body = {"error": {"message": f"Incorrect API key provided: {KEY}", "code": "invalid_api_key"}}
    env.setattr(check_models, "build_openai_client", lambda *a: _client_with(401, body))

    exit_code = check_models.main([], env_file=None)

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "Could not list models" in out
    assert KEY not in out
