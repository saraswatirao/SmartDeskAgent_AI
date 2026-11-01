"""Walking skeleton behaviour at the primary seam: the Application Service (ticket 01)."""

from smartdesk.app.service import ApplicationService
from smartdesk.llm.fake import ScriptedLLM


def test_employee_message_gets_a_reply_from_the_model() -> None:
    llm = ScriptedLLM(["Hello! I'm SmartDesk. How can I help?"])
    service = ApplicationService(llm=llm)
    session_id = service.start_session()

    reply = service.send_message(session_id, "Hi there")

    assert reply.session_id == session_id
    assert reply.text == "Hello! I'm SmartDesk. How can I help?"


def test_conversation_context_is_kept_within_a_session() -> None:
    llm = ScriptedLLM(["First reply", "Second reply"])
    service = ApplicationService(llm=llm)
    session_id = service.start_session()

    service.send_message(session_id, "first message")
    service.send_message(session_id, "second message")

    # The model saw the whole conversation so far on the second turn.
    second_call = llm.calls[1]
    assert [t.content for t in second_call] == ["first message", "First reply", "second message"]


def test_sessions_do_not_share_conversation_context() -> None:
    llm = ScriptedLLM(["Reply A", "Reply B"])
    service = ApplicationService(llm=llm)
    session_a = service.start_session()
    session_b = service.start_session()

    service.send_message(session_a, "message in A")
    service.send_message(session_b, "message in B")

    assert [t.content for t in llm.calls[1]] == ["message in B"]


def test_new_conversation_discards_previous_context() -> None:
    llm = ScriptedLLM(["Old reply", "Fresh reply"])
    service = ApplicationService(llm=llm)
    old_session = service.start_session()
    service.send_message(old_session, "old message")

    new_session = service.new_conversation(old_session)
    service.send_message(new_session, "new message")

    assert new_session != old_session
    assert [t.content for t in llm.calls[1]] == ["new message"]
    assert service.history(old_session) == []
