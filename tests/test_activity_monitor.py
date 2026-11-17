"""Monitor reports runtime state and the actual trace metadata field, without networking."""

import pytest
from streamlit.testing.v1 import AppTest

from smartdesk.observability import tracing


@pytest.mark.parametrize(
    ("configured", "active", "expected"),
    [("false", False, "disabled"), ("true", False, "unavailable"), ("true", True, "enabled")],
)
def test_monitor_runtime_states_and_safe_values(monkeypatch, configured, active, expected):
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    monkeypatch.setenv("LANGSMITH_TRACING", configured)
    monkeypatch.setenv("LANGSMITH_PROJECT", "configured-project")
    monkeypatch.setenv("LANGSMITH_API_KEY", "secret-must-not-appear")
    monkeypatch.setattr(tracing, "enabled", lambda: active)
    monkeypatch.setattr(tracing, "project", lambda: "runtime-project" if active else None)
    at = AppTest.from_string("""
from smartdesk.ui.activity_monitor import activity_monitor
activity_monitor("demo-conversation")
""").run()
    assert not at.exception
    banners = [*at.success, *at.warning, *at.info]
    assert any(expected in b.value for b in banners)
    assert at.code[0].value == 'thread_id = "demo-conversation"'
    text = " ".join(t.value for t in at.text)
    assert ("runtime-project" if active else "configured-project") in text
    rendered = " ".join(str(element.proto) for element in at if hasattr(element, "proto"))
    assert "secret-must-not-appear" not in rendered
    assert at.get("link_button")[0].proto.url == "https://smith.langchain.com"
