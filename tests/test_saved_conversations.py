"""Saved chats restore context without replaying turns or crossing account boundaries."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smartdesk.app.service import ApplicationService
from smartdesk.auth import Identity
from smartdesk.drafting.models import Action, TicketDraft
from smartdesk.llm.fake import OfflineLLM

EMAIL = "sara@novatech.example"


def service_at(path: Path) -> ApplicationService:
    return ApplicationService(llm=OfflineLLM(), require_auth=True, conversation_path=path)


def test_saved_chat_survives_new_chat_logout_and_restart(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite3"
    service = service_at(path)
    with service.authenticated(Identity(EMAIL)):
        first = service.start_session()
        service.send_message(first, "Hello")
        original = service.history(first)
        second = service.new_conversation(first)
        assert service.history(second) == []
        assert service.history(first) == original
        service.end_session(first)
        assert service.saved_conversations()[0][0] == first
    restarted = service_at(path)
    with restarted.authenticated(Identity("other@novatech.example")):
        assert restarted.saved_conversations() == []
        with pytest.raises(PermissionError):
            restarted.resume_conversation(first)
    with pytest.raises(PermissionError):
        restarted.resume_conversation(first)
    with restarted.authenticated(Identity(EMAIL)):
        restarted.resume_conversation(first)
        assert restarted.history(first) == original
        restarted.resume_conversation(first)
        assert restarted.history(first) == original
        restarted.send_message(first, "Thanks")
        assert len(restarted.history(first)) == len(original) + 2
        assert len(restarted.saved_conversations()) == 1


def test_ticket_navigation_does_not_create_saved_chat(tmp_path: Path) -> None:
    service = service_at(tmp_path / "history.sqlite3")
    assert service._conversations is not None
    with service.authenticated(Identity(EMAIL)):
        session = service.start_session()
        service.check_my_tickets(session)
        assert service.saved_conversations() == []
        assert service._conversations.list_for(EMAIL) == []
        service.send_message(session, "Hello")
        assert service.saved_conversations()[0][1] == "Hello"
        before = service._conversations.load(session, EMAIL)
        service.check_my_tickets(session)
        assert service._conversations.load(session, EMAIL) == before


def test_legacy_navigation_only_snapshot_is_hidden_without_deleting(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite3"
    service = service_at(path)
    assert service._conversations is not None
    with service.authenticated(Identity(EMAIL)):
        session = service.start_session()
        service.check_my_tickets(session)
        state = dict(service._state(session))
        kind, payload = service._checkpointer.serde.dumps_typed(state)
        service._conversations.save(session, EMAIL, "Check my tickets.", kind, payload)
    restarted = service_at(path)
    assert restarted._conversations is not None
    with restarted.authenticated(Identity(EMAIL)):
        assert restarted.saved_conversations() == []
        assert len(restarted._conversations.list_for(EMAIL)) == 1
        restarted.resume_conversation(session)
        restarted.send_message(session, "Hello")
        assert restarted.saved_conversations()[0][1] == "Hello"


def test_history_ui_resumes_owned_chat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from smartdesk.auth import AccountStore

    accounts = AccountStore(tmp_path / "accounts.sqlite3")
    accounts.create_user(EMAIL, "DemoPassword!26")
    token = accounts.login(EMAIL, "DemoPassword!26")
    assert token is not None
    monkeypatch.setenv("SMARTDESK_AUTH_DB_PATH", str(accounts.path))
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    service = service_at(tmp_path / "history.sqlite3")
    with service.authenticated(Identity(EMAIL)):
        old = service.start_session()
        service.send_message(old, "Hello")
    app = Path(__file__).parents[1] / "src/smartdesk/ui/streamlit_app.py"
    at = AppTest.from_file(str(app), default_timeout=30)
    at.session_state["smartdesk_service"] = service
    at.session_state["sd-auth-token"] = token
    at.run()
    at.button(key="sd-nav-history").click().run()
    assert not at.exception
    at.button(key=f"sd-resume-{old}").click().run()
    assert not at.exception
    assert at.session_state.session_id == old
    assert at.chat_input
    at.button(key="sd-new").click().run()
    assert at.session_state.session_id != old
    at.button(key="sd-sign-out").click().run()
    assert not at.exception
    assert accounts.resolve(token) is None
    with service.authenticated(Identity(EMAIL)):
        assert service.saved_conversations()[0][0] == old


def test_resume_restores_draft_without_replaying_confirmation(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite3"
    service = service_at(path)
    draft = TicketDraft("draft-1", 2, EMAIL, "VPN issue", "Cannot connect")
    with service.authenticated(Identity(EMAIL)):
        session = service.start_session()
        service.send_message(session, "Hello")
        # Seed a pending workflow snapshot, including an old input action that must not replay.
        service._graph.update_state(
            service._config(session),
            {"draft": draft, "action": Action("confirm_draft", "draft-1", 2)},
        )
        service._save_conversation(session)
    restarted = service_at(path)
    with restarted.authenticated(Identity(EMAIL)):
        restarted.resume_conversation(session)
        assert restarted.session_view(session).draft == draft
        assert restarted.session_view(session).ticket_result is None
        assert restarted._state(session)["action"] is None
        assert len(restarted.history(session)) == 2
