"""Startup configuration validation (AC-G10, AC-K1)."""

import pytest

from smartdesk.config import ConfigurationError, load_settings


def test_valid_configuration_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")

    settings = load_settings(env_file=None)

    assert settings.llm_provider == "offline"


def test_missing_required_setting_is_reported_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SMARTDESK_LLM_PROVIDER", raising=False)

    with pytest.raises(ConfigurationError) as excinfo:
        load_settings(env_file=None)

    assert excinfo.value.missing == ["SMARTDESK_LLM_PROVIDER"]
    assert "SMARTDESK_LLM_PROVIDER" in str(excinfo.value)


def test_openai_provider_requires_key_and_model_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "")  # an empty value counts as missing
    for name in ("SMARTDESK_CHAT_MODEL", "SMARTDESK_EMBEDDING_MODEL", "SMARTDESK_FALLBACK_MODEL"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ConfigurationError) as excinfo:
        load_settings(env_file=None)

    assert excinfo.value.missing == [
        "OPENAI_API_KEY",
        "SMARTDESK_CHAT_MODEL",
        "SMARTDESK_EMBEDDING_MODEL",
    ]


def test_openai_configuration_loads_with_optional_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-do-not-print-0123456789")
    monkeypatch.setenv("SMARTDESK_CHAT_MODEL", "chat-model-id")
    monkeypatch.setenv("SMARTDESK_EMBEDDING_MODEL", "embedding-model-id")
    monkeypatch.delenv("SMARTDESK_FALLBACK_MODEL", raising=False)

    settings = load_settings(env_file=None)

    assert settings.chat_model == "chat-model-id"
    assert settings.fallback_model is None
    assert settings.llm_timeout_seconds > 0
    assert "sk-test" not in repr(settings)


def test_invalid_setting_is_reported_without_revealing_any_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "super-secret-looking-value")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-do-not-print-0123456789")

    with pytest.raises(ConfigurationError) as excinfo:
        load_settings(env_file=None)

    message = str(excinfo.value)
    assert excinfo.value.invalid == ["SMARTDESK_LLM_PROVIDER"]
    assert "super-secret-looking-value" not in message
    assert "sk-test-do-not-print" not in message
