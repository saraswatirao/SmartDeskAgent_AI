"""Feedback persistence and UI behaviour, without model or external service calls."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from streamlit.delta_generator import DeltaGenerator
from streamlit.testing.v1 import AppTest

from smartdesk.app.service import ApplicationService
from smartdesk.auth import AccountStore, Identity
from smartdesk.feedback import FeedbackStore
from smartdesk.llm.fake import OfflineLLM
from smartdesk.ui.login import authenticated_request

APP = str(Path(__file__).parents[1] / "src/smartdesk/ui/streamlit_app.py")


def test_dialog_submission_restores_identity_outside_the_main_page(tmp_path: Path) -> None:
    accounts = AccountStore(tmp_path / "accounts.sqlite3")
    accounts.create_user("sara@novatech.test", "DemoPassword!26")
    token = accounts.login("sara@novatech.test", "DemoPassword!26")
    assert token
    service = ApplicationService(
        llm=OfflineLLM(), require_auth=True, feedback_path=tmp_path / "feedback.sqlite3"
    )
    with authenticated_request(service, accounts, token):
        session = service.start_session()
        service.send_message(session, "Hello")
    # Simulate a separate fragment submission after main()'s identity scope has ended.
    with pytest.raises(PermissionError):
        service.save_conversation_feedback(session, "Needs more detail.")
    with authenticated_request(service, accounts, token):
        service.save_conversation_feedback(session, "Needs more detail.")
        assert service.conversation_feedback(session) == "Needs more detail."
    accounts.logout(token)
    with (
        pytest.raises(PermissionError, match="expired"),
        authenticated_request(service, accounts, token),
    ):
        service.save_conversation_feedback(session, "Must not be saved")


def test_ratings_and_comments_persist_and_updates_do_not_duplicate(tmp_path: Path) -> None:
    path = tmp_path / "feedback.sqlite3"
    store = FeedbackStore(path)
    store.rate("conversation", "owner", 1, "hash", 1)
    store.rate("conversation", "owner", 1, "hash", -1)
    store.save_comment("conversation", "owner", "First comment")
    store.save_comment("conversation", "owner", "Revised comment")
    reopened = FeedbackStore(path)
    assert reopened.rating("conversation", "owner", 1, "hash") == -1
    assert reopened.rating("conversation", "other", 1, "hash") is None
    assert reopened.rating("other", "owner", 1, "hash") is None
    assert reopened.rating("conversation", "owner", 1, "different-response") is None
    assert reopened.comment("conversation", "owner") == "Revised comment"
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM ratings").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 1


def test_feedback_cannot_access_another_users_conversation(tmp_path: Path) -> None:
    service = ApplicationService(
        llm=OfflineLLM(), require_auth=True, feedback_path=tmp_path / "feedback.sqlite3"
    )
    with service.authenticated(Identity("first@novatech.test")):
        session = service.start_session()
        service.send_message(session, "Hello")
        before = service.history(session)
        service.rate_answer(session, 1, -1)
        service.save_conversation_feedback(session, "Please improve clarity.")
        assert service.history(session) == before
        for turn in (-1, 0, 100):
            with pytest.raises(ValueError):
                service.rate_answer(session, turn, 1)
        with pytest.raises(ValueError):
            service.rate_answer(session, 1, 0)
        for comment in (" ", "x" * 2001):
            with pytest.raises(ValueError):
                service.save_conversation_feedback(session, comment)
    with service.authenticated(Identity("second@novatech.test")):
        for operation in (
            lambda: service.answer_rating(session, 1),
            lambda: service.rate_answer(session, 1, 1),
            lambda: service.conversation_feedback(session),
            lambda: service.save_conversation_feedback(session, "Not mine"),
        ):
            with pytest.raises(PermissionError):
                operation()


def test_ui_rates_answers_and_saves_conversation_comment_without_chat_turns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    confirmation_events = []
    original_success = DeltaGenerator.success

    def record_success(self, body, *args, **kwargs):
        confirmation_events.append(body)
        return original_success(self, body, *args, **kwargs)

    monkeypatch.setattr(DeltaGenerator, "success", record_success)
    service = ApplicationService(llm=OfflineLLM(), feedback_path=tmp_path / "feedback.sqlite3")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["smartdesk_service"] = service
    at.run()
    assert at.button(key="sd-leave-feedback").disabled
    at.chat_input[0].set_value("Hello").run()
    assert not at.exception
    session = at.session_state.session_id
    history = service.history(session)
    at.button(key="sd-rate-1--1").click().run()
    assert not at.exception
    assert service.answer_rating(session, 1) == -1
    assert at.button(key="sd-rate-1--1").proto.type == "primary"
    at.button(key="sd-rate-1-1").click().run()
    assert service.answer_rating(session, 1) == 1
    at.button(key="sd-leave-feedback").click().run()
    assert not at.exception
    at.text_area[0].set_value("The explanation could be clearer.")
    at.button(key="sd-feedback-submit").click().run()
    assert not at.exception
    assert not at.text_area
    assert confirmation_events == ["Thanks—your feedback has been saved."]
    assert not at.success
    assert not any("feedback has been saved" in c.value for c in at.caption)
    assert "sd-feedback-open" not in at.session_state
    assert service.conversation_feedback(session) == "The explanation could be clearer."
    assert service.history(session) == history
    at.button(key="sd-leave-feedback").click().run()
    assert at.text_area[0].value == "The explanation could be clearer."
    at.text_area[0].set_value("Do not save this")
    at.button(key="sd-feedback-cancel").click().run()
    assert service.conversation_feedback(session) == "The explanation could be clearer."
    at.button(key="sd-new").click().run()
    assert service.conversation_feedback(at.session_state.session_id) == ""
    assert at.button(key="sd-leave-feedback").disabled
