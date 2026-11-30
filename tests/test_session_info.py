"""Session UI reports recorded data without model calls or fabricated routing."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smartdesk.app.service import ApplicationService
from smartdesk.auth import Identity
from smartdesk.conversation import Turn
from smartdesk.llm.fake import OfflineLLM
from smartdesk.routing.responders import TurnOutcome
from smartdesk.ui.session_info import routing_labels


def test_session_summary_is_owner_scoped_and_survives_resume(tmp_path: Path) -> None:
    service = ApplicationService(
        llm=OfflineLLM(), require_auth=True, conversation_path=tmp_path / "chats.sqlite3"
    )
    with service.authenticated(Identity("sara@novatech.example")):
        session = service.start_session()
        service.send_message(session, "Hello")
        service._graph.update_state(
            service._config(session),
            {
                "outcome": TurnOutcome(Turn("assistant", "Hi"), "small_talk"),
                "latest_question_outcome": TurnOutcome(Turn("assistant", "Hi"), "small_talk"),
            },
        )
        summary = service.session_summary(session)
        assert summary["employee_messages"] == summary["assistant_replies"] == 1
        assert routing_labels(summary) == (
            "Greeting or small talk",
            "Direct response",
            "Response provided",
        )
        service._save_conversation(session)
        service.end_session(session)
        service.resume_conversation(session)
        assert service.session_summary(session) == summary
    with service.authenticated(Identity("other@novatech.example")):
        import pytest

        with pytest.raises(PermissionError):
            service.session_summary(session)


def test_session_ui_empty_and_feedback_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    service = ApplicationService(llm=OfflineLLM(), feedback_path=tmp_path / "feedback.sqlite3")
    app = Path(__file__).parents[1] / "src/smartdesk/ui/streamlit_app.py"
    at = AppTest.from_file(str(app), default_timeout=30)
    at.session_state["smartdesk_service"] = service
    at.run()
    at.button(key="sd-nav-discover").click().run()
    assert not at.exception
    assert any(i.value == "No routing activity yet." for i in at.info)
    at.button(key="sd-nav-chat").click().run()
    at.chat_input[0].set_value("Hello").run()
    session = at.session_state.session_id
    service.rate_answer(session, 1, 1)
    service.save_conversation_feedback(session, "Helpful")
    at.button(key="sd-nav-discover").click().run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Rated answers: **1**" in text
    assert "Conversation comment: **Submitted**" in text
    assert any("development-mode" in i.value for i in at.info)


def test_navigation_preserves_question_route_and_visible_counts(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite3"
    service = ApplicationService(llm=OfflineLLM(), require_auth=True, conversation_path=path)
    question = "How do I change the bank account my salary goes to?"
    with service.authenticated(Identity("sara@novatech.example")):
        session = service.start_session()
        service.send_message(session, "Hello")
        service.send_message(session, question)
        recorded = TurnOutcome(
            Turn("assistant", "Information unavailable"),
            "knowledge_base_question",
            answer_coverage="unanswered",
            agent="hr",
        )
        service._graph.update_state(service._config(session), {"latest_question_outcome": recorded})
        service.accept_offer(session)
        service.confirm_draft(session, "offline-draft", 1)
        service.check_my_tickets(session)
        summary = service.session_summary(session)
        assert summary["employee_messages"] == summary["assistant_replies"] == 4
        assert summary["latest_request"] == question
        assert summary["intent"] == "knowledge_base_question"
        assert summary["agent"] == "hr"
        service.view_ticket(session, "SD-1")
        service.more_tickets(session)
        assert service.session_summary(session) == summary
    restarted = ApplicationService(llm=OfflineLLM(), require_auth=True, conversation_path=path)
    with restarted.authenticated(Identity("sara@novatech.example")):
        restarted.resume_conversation(session)
        assert restarted.session_summary(session) == summary
