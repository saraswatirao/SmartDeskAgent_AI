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
