"""Escalation offers, Personal Requests, Out-of-Scope Requests and small talk (ticket 17).

At the Application Service seam, with the scripted fake model playing the Intent Classifier and
the answer generator. Accepting an offer and drafting a Ticket are tested in ticket 06; nothing
here can create a Ticket.
"""

import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from smartdesk.answering.engine import SELF_SERVICE_INSTRUCTIONS, AnswerEngine
from smartdesk.answering.presentation import NOT_RELIABLE
from smartdesk.app.service import ApplicationService, Reply
from smartdesk.drafting.flow import ASK_EMAIL
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder, ScriptedLLM
from smartdesk.observability.logging import LOGGER_NAME
from smartdesk.retrieval.index import Retriever, build_index, expectations_for, open_index
from smartdesk.routing.responders import (
    ESCALATION_OFFER_TEXT,
    NO_SELF_SERVICE,
    OUT_OF_SCOPE,
    PERSONAL_LIMITS,
    WHICH_TOPIC,
    EscalationOffer,
    UnresolvedRequest,
    is_bare_confirmation,
)

FIXTURES = Path(__file__).parent / "fixtures" / "kb"
MIN_SCORE = 0.2


def intent(name: str, search_query: str = "", topic: str = "none") -> dict[str, object]:
    return {
        "intent": name,
        "search_query": search_query,
        "ticket_topic": topic,
        "domain": "none",
        "sub_questions": [],
        "sensitive": False,
    }


def generated(
    *parts: tuple[str, str, str, list[str]], clarify: list[str] | None = None
) -> dict[str, object]:
    return {
        "needs_clarification": clarify is not None,
        "clarification_labels": clarify or [],
        "components": [
            {"question_part": q, "status": status, "answer": text, "passage_labels": labels}
            for q, status, text, labels in parts
        ],
    }


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    opened = open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=5)
    yield opened
    opened.close()


class Session:
    def __init__(self, llm: ScriptedLLM, retriever: Retriever) -> None:
        engine = AnswerEngine(llm, retriever, min_score=MIN_SCORE)
        self.service = ApplicationService(llm=llm, answers=engine)
        self.session_id = self.service.start_session()

    def send(self, text: str) -> Reply:
        return self.service.send_message(self.session_id, text)

    def offer(self) -> EscalationOffer | None:
        return self.service.escalation_offer(self.session_id)

    def ticket_request(self) -> UnresolvedRequest | None:
        """The request a started Ticket is about, while SmartDesk waits for the email."""
        pending = self.service.session_view(self.session_id).pending
        return pending.request if pending else None


# --- Unanswered Questions and Partial Answers -----------------------------------------------


def test_an_unanswered_question_ends_with_an_offer_recorded_in_the_session(
    retriever: Retriever,
) -> None:
    session = Session(ScriptedLLM([intent("knowledge_base_question")]), retriever)

    reply = session.send("printer toner cartridge jammed")  # stopped by the retrieval gate

    assert reply.text.endswith(ESCALATION_OFFER_TEXT)
    assert session.offer() == EscalationOffer(
        UnresolvedRequest("printer toner cartridge jammed", "unanswered"), "unanswered"
    )


def test_a_partial_answer_offers_a_ticket_for_the_unanswered_part(retriever: Retriever) -> None:
    message = "How many sick days do I get, and can I encash unused earned leave?"
    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            generated(
                ("How many sick days do I get", "answered", "Eight days a year.", ["P1"]),
                ("can I encash unused earned leave", "unanswered", "", []),
            ),
        ]
    )
    session = Session(llm, retriever)

    reply = session.send(message)

    assert reply.text.startswith("Eight days a year.")
    assert '"can I encash unused earned leave"' in reply.text
    assert reply.text.endswith(ESCALATION_OFFER_TEXT) and reply.citations
    assert session.offer() == EscalationOffer(
        UnresolvedRequest(message, "partially_answered", ("can I encash unused earned leave",)),
        "partially_answered",
    )


def test_a_fully_answered_question_makes_no_offer(retriever: Retriever) -> None:
    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            generated(("How many sick days", "answered", "Eight days a year.", ["P1"])),
        ]
    )
    session = Session(llm, retriever)

    reply = session.send("How many sick days do I get?")

    assert ESCALATION_OFFER_TEXT not in reply.text and session.offer() is None


def test_an_offer_is_only_kept_for_the_turn_that_made_it(retriever: Retriever) -> None:
    llm = ScriptedLLM([intent("knowledge_base_question"), intent("small_talk"), "You're welcome!"])
    session = Session(llm, retriever)

    session.send("printer toner cartridge jammed")
    assert session.offer() is not None
    session.send("ok thanks")

    assert session.offer() is None


def test_a_clarifying_question_never_offers_a_ticket(retriever: Retriever) -> None:
    message = "How many sick days do I get, and can I encash unused earned leave?"
    labels: dict[str, str] = {}
    for i, hit in enumerate(retriever.search(message), start=1):
        labels.setdefault(hit.chunk.document_id, f"P{i}")
    llm = ScriptedLLM([intent("knowledge_base_question"), generated(clarify=list(labels.values()))])
    session = Session(llm, retriever)

    reply = session.send(message)

    assert reply.text.count("?") == 1 and ESCALATION_OFFER_TEXT not in reply.text
    assert session.offer() is None


# --- Personal Requests (D-02) ---------------------------------------------------------------


def test_a_personal_request_gets_cited_self_service_guidance_and_no_offer(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [
            intent("personal_request", "How do I reset my password?"),
            generated(
                ("Reset my password", "answered", "Use the self-service portal.", ["P1"]),
            ),
        ]
    )
    session = Session(llm, retriever)

    reply = session.send("Reset my password for me")

    assert reply.text == f"{PERSONAL_LIMITS}\n\nUse the self-service portal."
    assert reply.citations
    assert session.offer() is None
    assert llm.instructions[1].startswith(SELF_SERVICE_INSTRUCTIONS.split("{")[0])


def test_a_personal_request_without_guidance_says_so_and_offers_a_ticket(
    retriever: Retriever,
) -> None:
    message = "What was my exact salary credited last month?"
    llm = ScriptedLLM(
        [
            intent("personal_request", message),
            generated((message, "unanswered", "", [])),
        ]
    )
    session = Session(llm, retriever)

    reply = session.send(message)

    assert reply.text == f"{PERSONAL_LIMITS}\n\n{NO_SELF_SERVICE}\n\n{ESCALATION_OFFER_TEXT}"
    assert session.offer() == EscalationOffer(
        UnresolvedRequest(message, "unanswered"), "personal_request"
    )


def test_a_personal_request_stopped_by_the_gate_never_reaches_the_generator(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM([intent("personal_request")])
    session = Session(llm, retriever)

    reply = session.send("printer toner cartridge jammed")

    assert reply.text.startswith(PERSONAL_LIMITS) and reply.text.endswith(ESCALATION_OFFER_TEXT)
    assert len(llm.calls) == 1


def test_guidance_that_did_not_work_starts_a_ticket_for_the_original_request(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [
            intent("personal_request", "How do I reset my password?"),
            generated(("Reset my password", "answered", "Use the self-service portal.", ["P1"])),
            intent("ticket_request", topic="previous_topic"),
        ]
    )
    session = Session(llm, retriever)
    session.send("Reset my password for me")

    failed = "I tried the portal and it didn't work"
    reply = session.send(failed)

    assert reply.text == ASK_EMAIL  # ticket 06: straight into the Ticket flow, no second offer
    assert session.ticket_request() == UnresolvedRequest(
        "Reset my password for me", "answered", follow_ups=(failed,)
    )


def test_asking_for_a_ticket_starts_the_ticket_flow_without_a_second_offer(
    retriever: Retriever,
) -> None:
    session = Session(ScriptedLLM([intent("ticket_request")]), retriever)

    reply = session.send("Can you raise a ticket with IT for me?")

    assert reply.text == ASK_EMAIL and session.offer() is None
    assert session.ticket_request() == UnresolvedRequest("Can you raise a ticket with IT for me?")


# --- Out-of-Scope Requests and small talk ---------------------------------------------------


def test_an_out_of_scope_request_is_redirected_without_retrieval_or_offer(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM([intent("out_of_scope")])
    session = Session(llm, retriever)

    reply = session.send("What's the cricket score?")

    assert reply.text == OUT_OF_SCOPE and "ticket" not in reply.text.lower()
    assert reply.citations == () and session.offer() is None
    assert len(llm.calls) == 1  # only the classifier; no model-written text


def test_a_greeting_gets_a_natural_reply_without_an_offer(retriever: Retriever) -> None:
    llm = ScriptedLLM([intent("small_talk"), "Hello! How can I help you today?"])
    session = Session(llm, retriever)

    reply = session.send("Good morning!")

    assert reply.text == "Hello! How can I help you today?" and session.offer() is None


# --- privacy -----------------------------------------------------------------------------------


def test_the_offer_reason_is_logged_but_never_the_question(
    retriever: Retriever, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    session = Session(ScriptedLLM([intent("knowledge_base_question")]), retriever)

    session.send("printer toner cartridge jammed")

    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == LOGGER_NAME]
    turn = next(r for r in records if r["event"] == "turn_completed")
    assert turn["escalation_offer"] == "unanswered"
    assert "toner" not in json.dumps(records)


def test_an_offer_survives_the_session_checkpoint(
    retriever: Retriever, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)
    llm = ScriptedLLM([intent("small_talk"), "Hi!", intent("knowledge_base_question")])
    session = Session(llm, retriever)

    session.send("hello")
    session.send("printer toner cartridge jammed")

    assert isinstance(session.offer(), EscalationOffer)
    assert not [r for r in caplog.records if "unregistered type" in r.getMessage()]


def test_the_self_service_question_guides_the_generator_and_braces_are_safe(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [
            intent("personal_request", "How do I reset my {password}?"),
            generated(("Reset my password", "answered", "Use the self-service portal.", ["P1"])),
        ]
    )
    session = Session(llm, retriever)

    session.send("Reset my {password} for me")

    assert '"How do I reset my {password}?"' in llm.instructions[1]
    assert "<passage" in llm.instructions[1]


# --- the original issue is kept for the Ticket Draft (ticket 06) ---------------------------


PARTIAL_QUESTION = "How many sick days do I get, and can I encash unused earned leave?"


def partial_answer() -> dict[str, object]:
    return generated(
        ("How many sick days do I get", "answered", "Eight days a year.", ["P1"]),
        ("can I encash unused earned leave", "unanswered", "", []),
    )


def test_asking_for_a_ticket_after_a_partial_answer_keeps_the_unanswered_part(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            partial_answer(),
            intent("ticket_request", topic="previous_topic"),
        ]
    )
    session = Session(llm, retriever)
    session.send(PARTIAL_QUESTION)

    session.send("Yes, please raise a ticket for the encashment part")

    assert session.ticket_request() == UnresolvedRequest(
        PARTIAL_QUESTION,
        "partially_answered",
        ("can I encash unused earned leave",),
        ("Yes, please raise a ticket for the encashment part",),
    )


def test_an_older_issue_is_not_carried_into_an_unrelated_ticket_request(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            partial_answer(),
            intent("small_talk"),
            "You're welcome!",
            intent("ticket_request", topic="previous_topic"),
        ]
    )
    session = Session(llm, retriever)
    session.send(PARTIAL_QUESTION)
    session.send("thanks")

    session.send("Please raise a ticket: my laptop screen is cracked")

    assert session.ticket_request() == UnresolvedRequest(
        "Please raise a ticket: my laptop screen is cracked"
    )


def test_a_personal_request_overview_retry_keeps_the_self_service_safeguards(
    retriever: Retriever,
) -> None:
    from smartdesk.answering.engine import SELF_SERVICE_OVERVIEW_INSTRUCTIONS

    message = "my sick leave and earned leave"
    labels: dict[str, str] = {}
    for i, hit in enumerate(retriever.search(message), start=1):
        if hit.chunk.document_id == "FX-HR-01":
            labels.setdefault(hit.chunk.chunk_id, f"P{i}")
    first, second = list(labels.values())[:2]
    llm = ScriptedLLM(
        [
            intent("personal_request", "How do I check my leave balance?"),
            generated(clarify=[first, second]),
            generated(("my sick leave", "answered", "Check PeopleHub.", [first])),
        ]
    )

    reply = Session(llm, retriever).send(message)

    assert "Check PeopleHub." in reply.text
    prefix = SELF_SERVICE_OVERVIEW_INSTRUCTIONS.split("{")[0]
    assert llm.instructions[2].startswith(prefix)
    assert "never present a general policy figure" in llm.instructions[2]


def test_an_unreliable_personal_request_answer_is_not_reported_as_missing_guidance(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [
            intent("personal_request", "How do I reset my password?"),
            generated(("Reset my password", "answered", "Use the portal.", ["P99"])),
        ]
    )
    session = Session(llm, retriever)

    reply = session.send("Reset my password for me")

    assert NOT_RELIABLE in reply.text and NO_SELF_SERVICE not in reply.text
    assert reply.text.endswith(ESCALATION_OFFER_TEXT)


# --- which request a ticket request is about -----------------------------------------------


def reset_guidance_then(*follow_ups: dict[str, object]) -> ScriptedLLM:
    return ScriptedLLM(
        [
            intent("personal_request", "How do I reset my password?"),
            generated(("Reset my password", "answered", "Use the self-service portal.", ["P1"])),
            *follow_ups,
        ]
    )


def test_confirmations_are_not_kept_but_troubleshooting_details_are(
    retriever: Retriever,
) -> None:
    llm = reset_guidance_then(
        intent("ticket_request", topic="previous_topic"),
        intent("ticket_request", topic="previous_topic"),
    )
    session = Session(llm, retriever)
    session.send("Reset my password for me")
    session.send("I tried the portal and it didn't work")

    session.send("yes")  # while SmartDesk waits for the email

    assert session.ticket_request() == UnresolvedRequest(
        "Reset my password for me",
        "answered",
        follow_ups=("I tried the portal and it didn't work",),
    )


def test_a_new_problem_right_after_an_answer_is_not_linked_to_it(retriever: Retriever) -> None:
    llm = reset_guidance_then(intent("ticket_request", topic="new_problem"))
    session = Session(llm, retriever)
    session.send("Reset my password for me")

    session.send("Please raise a ticket: my laptop screen is cracked")

    assert session.ticket_request() == UnresolvedRequest(
        "Please raise a ticket: my laptop screen is cracked"
    )


def test_an_unclear_topic_gets_a_question_instead_of_a_guess(retriever: Retriever) -> None:
    llm = reset_guidance_then(
        intent("ticket_request", topic="unclear"),
        intent("ticket_request", topic="previous_topic"),
    )
    session = Session(llm, retriever)
    session.send("Reset my password for me")

    reply = session.send("Can you log a ticket?")

    assert reply.text == WHICH_TOPIC.format(question="Reset my password for me")
    assert session.ticket_request() is None  # nothing is linked yet

    session.send("The earlier one, the portal shows an error")

    request = session.ticket_request()
    assert request is not None and request.question == "Reset my password for me"
    assert request.follow_ups == ("The earlier one, the portal shows an error",)


def test_an_unclear_topic_with_no_earlier_request_is_a_new_request(retriever: Retriever) -> None:
    session = Session(ScriptedLLM([intent("ticket_request", topic="unclear")]), retriever)

    reply = session.send("Can you log a ticket for me?")

    assert reply.text == ASK_EMAIL
    assert session.ticket_request() == UnresolvedRequest("Can you log a ticket for me?")


def test_bare_confirmations_are_recognised_and_details_are_not() -> None:
    for message in ["yes", "Yes please!", "ok, go ahead", "Sure, raise a ticket", "please do it"]:
        assert is_bare_confirmation(message), message
    for message in ["It didn't work", "yes, but the portal shows error 403", "still locked out"]:
        assert not is_bare_confirmation(message), message
