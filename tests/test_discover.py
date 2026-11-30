"""Read-only KB navigation uses real repository documents, without external calls."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smartdesk.app.service import ApplicationService
from smartdesk.llm.fake import OfflineLLM

APP = str(Path(__file__).parents[1] / "src/smartdesk/ui/streamlit_app.py")


def test_kb_navigation_reads_document_without_changing_conversation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    service = ApplicationService(llm=OfflineLLM(), feedback_path=tmp_path / "feedback.sqlite3")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["smartdesk_service"] = service
    at.run()
    at.chat_input[0].set_value("Hello").run()
    session = at.session_state.session_id
    history = service.history(session)
    at.button(key="sd-nav-discover").click().run()
    assert not at.exception
    assert "Knowledge Base" in [tab.label for tab in at.tabs]
    assert any(s.value == "Your journey with SmartDesk" for s in at.subheader)
    assert any(s.value == "System architecture" for s in at.subheader)
    assert len(at.get("image")) == 1
    assert not any("content will be added next" in info.value for info in at.info)
    assert len([b for b in at.button if b.key == "sd-kb-view-IT-01"]) == 1
    at.button(key="sd-kb-view-IT-01").click().run()
    assert not at.exception
    assert any("Password rules" in m.value for m in at.markdown)
    assert any("Setting up MFA" in m.value for m in at.markdown)
    assert not any(b.key == "sd-kb-view-IT-01" for b in at.button)
    assert service.history(session) == history
    at.button(key="sd-kb-back").click().run()
    assert not at.exception
    assert at.button(key="sd-kb-view-IT-01")
    at.button(key="sd-nav-chat").click().run()
    assert not at.exception
    assert at.chat_input
    assert service.history(session) == history
