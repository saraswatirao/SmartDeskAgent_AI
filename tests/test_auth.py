"""Local authentication, expiry, service isolation, and bound ticket ownership (offline)."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smartdesk.answering.engine import AnswerEngine
from smartdesk.app.service import ApplicationService
from smartdesk.auth import AccountStore, Identity
from smartdesk.llm.fake import OfflineLLM, ScriptedLLM
from smartdesk.retrieval.vector_store import ScoredChunk
from smartdesk.ticketing.mock import InMemoryTicketing

EMAIL = "demo@novatech.example"
OTHER = "other@novatech.example"
PASSWORD = "Test!Login2026"
APP = str(Path(__file__).parents[1] / "src/smartdesk/ui/streamlit_app.py")


@pytest.fixture
def accounts(tmp_path: Path) -> AccountStore:
    store = AccountStore(tmp_path / "users.sqlite3")
    store.create_user(EMAIL, PASSWORD)
    return store


def test_salted_hashes_persist_without_plaintext(accounts: AccountStore) -> None:
    accounts.create_user(OTHER, PASSWORD)
    with closing(sqlite3.connect(accounts.path)) as db:
        rows = db.execute("SELECT salt,password_hash FROM users").fetchall()
    assert rows[0][0] != rows[1][0] and rows[0][1] != rows[1][1]
    assert PASSWORD.encode() not in accounts.path.read_bytes()
    reopened = AccountStore(accounts.path)
    token = reopened.login(" DEMO@NovaTech.Example ", PASSWORD)
    assert token and reopened.resolve(token) == Identity(EMAIL)
    assert token.encode() not in accounts.path.read_bytes()


@pytest.mark.parametrize("length", [9, 10, 16, 17])
def test_account_password_length_boundaries(tmp_path: Path, length: int) -> None:
    store = AccountStore(tmp_path / "users.sqlite3")
    password = "x" * length
    if 10 <= length <= 16:
        store.create_user(EMAIL, password)
        assert store.login(EMAIL, password)
    else:
        with pytest.raises(ValueError, match="10 and 16"):
            store.create_user(EMAIL, password)


def test_bad_password_unknown_account_and_sql_injection_fail(accounts: AccountStore) -> None:
    for email, password in [(EMAIL, "wrong"), (OTHER, PASSWORD), ("' OR 1=1 --", PASSWORD)]:
        assert accounts.login(email, password) is None
    assert accounts.resolve("invented-token") is None


def test_logout_expiry_and_disabled_accounts(accounts: AccountStore) -> None:
    token = accounts.login(EMAIL, PASSWORD)
    assert token
    accounts.logout(token)
    assert accounts.resolve(token) is None
    token = accounts.login(EMAIL, PASSWORD)
    assert token
    with closing(sqlite3.connect(accounts.path)) as db, db:
        db.execute("UPDATE sessions SET expires=0")
    assert accounts.resolve(token) is None
    token = accounts.login(EMAIL, PASSWORD)
    assert token
    with closing(sqlite3.connect(accounts.path)) as db, db:
        db.execute("UPDATE users SET active=0")
    assert accounts.resolve(token) is None
    assert accounts.login(EMAIL, PASSWORD) is None


def test_failed_attempts_are_limited_and_expire(accounts: AccountStore) -> None:
    for _ in range(5):
        assert accounts.login(EMAIL, "wrong") is None
    assert accounts.login(EMAIL, PASSWORD) is None
    with closing(sqlite3.connect(accounts.path)) as db, db:
        db.execute("UPDATE attempts SET until=0")
    assert accounts.login(EMAIL, PASSWORD)


def test_sessions_cannot_be_read_or_changed_by_another_user() -> None:
    service = ApplicationService(llm=OfflineLLM(), require_auth=True)
    with pytest.raises(PermissionError):
        service.start_session()
    with service.authenticated(Identity(EMAIL)):
        session = service.start_session()
        service.send_message(session, "Hello")
        assert service.session_view(session).email == EMAIL
    for identity in (None, Identity(OTHER)):
        if identity:
            with service.authenticated(identity):
                for operation in (
                    lambda: service.history(session),
                    lambda: service.send_message(session, "Hello"),
                    lambda: service.new_conversation(session),
                ):
                    with pytest.raises(PermissionError):
                        operation()
        else:
            with pytest.raises(PermissionError):
                service.history(session)
    with service.authenticated(Identity(EMAIL)):
        new_session = service.new_conversation(session)
        assert service.session_view(new_session).email == EMAIL
        assert service.history(new_session) == []
        with pytest.raises(PermissionError):
            service.history(session)


class EmptySearch:
    def search(self, query: str) -> list[ScoredChunk]:
        return []

    def close(self) -> None:
        pass


def test_ticket_creation_edits_and_lookup_are_bound_to_signed_in_email() -> None:
    def intent(name: str) -> dict[str, object]:
        return {
            "intent": name,
            "search_query": "",
            "ticket_topic": "new_problem",
            "domain": "none",
            "sub_questions": [],
            "sensitive": False,
        }

    llm = ScriptedLLM(
        [
            intent("ticket_request"),
            {
                "title": "Monitor flickers",
                "description": "The employee's monitor flickers.",
                "category": "IT",
                "category_uncertain": False,
                "needs_detail": False,
            },
            intent("email_provided"),
        ]
    )
    ticketing = InMemoryTicketing()
    foreign = ticketing.add_external_ticket(OTHER, "Other user's private ticket")
    service = ApplicationService(
        llm=llm,
        answers=AnswerEngine(llm, EmptySearch(), min_score=0.35),
        ticketing=ticketing,
        require_auth=True,
    )
    with service.authenticated(Identity(EMAIL)):
        session = service.start_session()
        service.send_message(session, "Create a ticket about my flickering monitor")
        draft = service.session_view(session).draft
        assert draft and draft.email == EMAIL
        reply = service.edit_draft(session, draft.draft_id, draft.version, email=OTHER)
        assert "signed-in email" in reply.text
        assert service.session_view(session).draft == draft
        service.send_message(session, OTHER)
        assert service.session_view(session).email == EMAIL
        service.confirm_draft(session, draft.draft_id, draft.version)
        assert len(ticketing.created) == 1 and ticketing.created[0].email == EMAIL
        service.check_my_tickets(session)
        status = service.session_view(session).status_view
        assert status and len(status.tickets) == 1 and status.tickets[0].key != foreign.key
        reply = service.view_ticket(session, foreign.key)
        assert "couldn't find" in reply.text
        assert "Other user's private ticket" not in reply.text


def test_login_screen_wrong_password_success_and_signout(
    accounts: AccountStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTDESK_AUTH_DB_PATH", str(accounts.path))
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    service = ApplicationService(llm=OfflineLLM(), require_auth=True)
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["smartdesk_service"] = service
    at.run()
    assert not at.exception
    assert not at.chat_input
    at.text_input[0].set_value(EMAIL)
    at.text_input[1].set_value("wrong")
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert at.error and not at.chat_input
    at.text_input[0].set_value(EMAIL)
    at.text_input[1].set_value(PASSWORD)
    next(b for b in at.button if b.label == "Sign in").click().run()
    assert not at.exception
    assert at.chat_input
    sidebar_html = "".join(
        str(getattr(block, "value", "")) for block in at.sidebar.get("html")
    )
    assert sidebar_html.count(f">{EMAIL}</p>") == 1
    assert "mailto:" not in sidebar_html
    assert "I can't see personal records" not in sidebar_html
    assert not at.caption
    token = at.session_state["sd-auth-token"]
    at.button(key="sd-sign-out").click().run()
    assert not at.exception
    assert not at.chat_input
    assert accounts.resolve(token) is None
