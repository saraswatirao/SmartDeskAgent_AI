"""The IT and HR agents, mixed questions, Sensitive Disclosures and Safety Emergencies
(tickets 33 and 18), end to end through the Application Service.

A scripted model plays every model call in order (classifier, then the agent's triage or
screen, then the answer or draft writer), and a small dedicated Knowledge Base is indexed with
deterministic hashing embeddings. Ticket creation uses the in-memory adapter.
"""

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from smartdesk.agents.base import answer_in_domain, merged_coverage
from smartdesk.agents.hr_agent import (
    CONFIDENTIAL_LEAD,
    CONFIDENTIAL_NO_TICKET,
    CONFIDENTIAL_QUERY,
    RECHECK_NOTE,
)
from smartdesk.agents.safety import (
    SAFETY_RESPONSE,
    WITHHELD,
    has_sensitive_terms,
    is_safety_emergency,
)
from smartdesk.answering.engine import AnswerEngine
from smartdesk.answering.models import GroundedAnswer
from smartdesk.answering.presentation import NO_INFORMATION
from smartdesk.app.service import ApplicationService
from smartdesk.conversation import Turn
from smartdesk.drafting.emails import only_an_email
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder, ScriptedLLM, ScriptedOutput
from smartdesk.observability.logging import LOGGER_NAME
from smartdesk.retrieval.index import (
    CROSS_DOMAIN_EXTRAS,
    Retriever,
    build_index,
    expectations_for,
    open_index,
)
from smartdesk.ticketing.mock import InMemoryTicketing

FIXTURES = Path(__file__).parent / "fixtures" / "kb-agents"
SAFETY_FILE = (
    Path(__file__).parents[1] / "knowledge-base" / "reference" / "safety-emergency-response.md"
)
JANE = "jane.doe@novatech.example"


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    opened = open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=5)
    yield opened
    opened.close()


@pytest.fixture(autouse=True)
def events(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    return caplog


# --- scripted model outputs --------------------------------------------------------------------


def intent(
    name: str,
    *,
    domain: str = "none",
    topic: str = "none",
    query: str = "",
    sub: list[tuple[str, str]] | None = None,
    sensitive: bool = False,
) -> dict[str, object]:
    return {
        "intent": name,
        "search_query": query,
        "ticket_topic": topic,
        "domain": domain,
        "sub_questions": [{"domain": d, "question": q} for d, q in (sub or [])],
        "sensitive": sensitive,
    }


def triage(
    kind: str = "how_to",
    *,
    explicit: bool = False,
    query: str = "",
    alternative: str = "",
    device: str = "",
    error: str = "",
    impact: str = "",
    priority: str = "none",
    reason: str = "",
) -> dict[str, object]:
    return {
        "kind": kind,
        "explicit_ticket_request": explicit,
        "search_query": query,
        "alternative_query": alternative,
        "device": device,
        "error_message": error,
        "started": "",
        "steps_tried": "",
        "impact": impact,
        "priority_signal": priority,
        "priority_reason": reason,
    }


def screen(kind: str, query: str = "") -> dict[str, object]:
    return {"kind": kind, "search_query": query, "alternative_query": ""}


def generated(part: str, status: str, text: str) -> dict[str, object]:
    return {
        "needs_clarification": False,
        "clarification_labels": [],
        "components": [
            {"question_part": part, "status": status, "answer": text, "passage_labels": ["P1"]}
        ],
    }


CHANNELS = generated(
    "raise a concern confidentially",
    "answered",
    "Use the NovaTech Speak Up line or talk to your HR business partner.",
)
PROPOSAL = {
    "title": "Laptop won't turn on",
    "description": "The employee's work laptop won't turn on.",
    "category": "IT",
    "category_uncertain": False,
    "needs_detail": False,
}


def make(
    retriever: Retriever, *outputs: ScriptedOutput, agents: bool = True
) -> tuple[ApplicationService, ScriptedLLM, InMemoryTicketing, str]:
    llm = ScriptedLLM(list(outputs))
    ticketing = InMemoryTicketing()
    service = ApplicationService(
        llm=llm,
        answers=AnswerEngine(llm, retriever, min_score=0.2),
        ticketing=ticketing,
        agents=agents,
    )
    return service, llm, ticketing, service.start_session()


def last_turn(caplog: pytest.LogCaptureFixture) -> dict[str, Any]:
    turns = [
        json.loads(r.getMessage())
        for r in caplog.records
        if r.name == LOGGER_NAME and '"turn_completed"' in r.getMessage()
    ]
    return turns[-1]


def cited(reply: Any) -> set[str]:
    return {c.document_id for c in reply.citations}


def open_it_draft(
    retriever: Retriever, *more: ScriptedOutput
) -> tuple[Any, ScriptedLLM, InMemoryTicketing, str]:
    """An explicit IT ticket request, the email, and the draft (version 1)."""
    service, llm, ticketing, sid = make(
        retriever,
        intent("ticket_request", domain="it", topic="new_problem"),
        triage(
            "problem_report",
            explicit=True,
            device="work laptop",
            priority="high",
            reason="can't work",
        ),
        PROPOSAL,
        *more,
    )
    service.send_message(sid, "Please raise a ticket: my laptop won't turn on.")
    service.send_message(sid, JANE)  # the direct reply to the email question
    assert service.session_view(sid).draft is not None
    return service, llm, ticketing, sid


# --- the IT Agent ----------------------------------------------------------------------------


def test_an_it_question_is_answered_by_the_it_agent_from_the_it_guides(
    retriever: Retriever, events: pytest.LogCaptureFixture
) -> None:
    service, llm, _, sid = make(
        retriever,
        intent("knowledge_base_question", domain="it", query="How do I connect to the VPN?"),
        triage("how_to", query="How do I connect to the VPN?"),
        generated("connect to the VPN", "answered", "Open the VPN client and sign in."),
    )

    reply = service.send_message(sid, "How do I connect to the VPN?")

    assert cited(reply) == {"AG-IT-01"}
    assert last_turn(events)["agent"] == "it"
    assert "IT support specialist" in llm.instructions[1]  # the agent's own triage call


def test_an_it_problem_gets_self_service_first_then_an_offer_asking_for_missing_facts(
    retriever: Retriever,
) -> None:
    service, llm, _, sid = make(
        retriever,
        intent("ticket_request", domain="it", topic="new_problem"),
        triage(
            "problem_report", query="Laptop won't turn on", priority="high", reason="can't work"
        ),
        generated(
            "laptop won't turn on", "partially_answered", "Hold the power button for 15 seconds."
        ),
        PROPOSAL,
    )

    reply = service.send_message(sid, "My laptop won't turn on.")

    assert cited(reply) == {"AG-IT-01"}  # the IT guide first, not a ticket at once
    assert "which device you're using and the exact error message" in reply.text
    assert service.session_view(sid).offer_open
    service.accept_offer(sid)
    service.send_message(sid, JANE)
    assert service.session_view(sid).draft is not None
    writer = llm.instructions[-1]  # the draft writer gets the agent's notes as data
    assert "Triage notes from SmartDesk's specialist" in writer
    assert "Suggested priority: High (can't work)" in writer


def test_an_explicit_it_ticket_request_starts_the_draft_at_once_with_the_triage_notes(
    retriever: Retriever,
) -> None:
    _, llm, ticketing, _ = open_it_draft(retriever)

    assert "Device: work laptop" in llm.instructions[-1]
    assert len(llm.calls) == 3  # classifier, triage, draft writer: no Knowledge Base answer
    assert ticketing.created == []  # nothing is created before the Employee confirms


def test_the_it_agent_searches_once_more_with_its_own_wording_when_nothing_is_found(
    retriever: Retriever,
) -> None:
    service, _, _, sid = make(
        retriever,
        intent("knowledge_base_question", domain="it"),
        triage("how_to", query="How do I connect to the VPN?"),  # the IT wording, for the retry
        generated("connect to the VPN", "answered", "Open the VPN client and sign in."),
    )

    reply = service.send_message(sid, "zzqx wqrt?")

    assert cited(reply) == {"AG-IT-01"}


# --- the HR Agent ----------------------------------------------------------------------------


def test_an_hr_question_is_screened_then_answered_from_the_hr_guides(
    retriever: Retriever, events: pytest.LogCaptureFixture
) -> None:
    service, llm, _, sid = make(
        retriever,
        intent("knowledge_base_question", domain="hr", query="How many sick days do I get?"),
        screen("policy_question", "How many sick days do I get?"),
        generated("sick days", "answered", "You get 8 days of sick leave per leave year."),
    )

    reply = service.send_message(sid, "How many sick days do I get?")

    assert cited(reply) == {"AG-HR-01"}
    assert "HR specialist" in llm.instructions[1]  # the agent's own screen
    assert last_turn(events)["agent"] == "hr"


def test_a_routine_payroll_issue_follows_the_normal_flow_with_an_offer(
    retriever: Retriever,
) -> None:
    service, _, _, sid = make(
        retriever,
        intent("knowledge_base_question", domain="hr"),
        screen("routine_issue", "What should I do if my salary is short?"),
        generated(
            "salary short", "partially_answered", "Check your payslip, then contact payroll."
        ),
    )

    reply = service.send_message(sid, "My salary was short this month.")

    assert cited(reply) == {"AG-PAY-01"}
    assert service.session_view(sid).offer_open  # AC-E5: not a Sensitive Disclosure
    assert CONFIDENTIAL_LEAD not in reply.text


# --- Sensitive Disclosures (ticket 18) ----------------------------------------------------------


def test_a_direct_disclosure_gets_the_confidential_channels_and_no_ticket(
    retriever: Retriever,
) -> None:
    service, llm, ticketing, sid = make(
        retriever,
        intent("sensitive_disclosure", domain="hr", sensitive=True),
        screen("sensitive_disclosure"),
        CHANNELS,
        intent("knowledge_base_question", domain="hr"),
        screen("policy_question", "How many sick days do I get?"),
        generated("sick days", "answered", "You get 8 days of sick leave per leave year."),
    )

    reply = service.send_message(sid, "My manager keeps making comments about my body.")

    assert reply.text.startswith(CONFIDENTIAL_LEAD)
    assert cited(reply) == {"AG-HR-02"}  # channels from approved content
    view = service.session_view(sid)
    assert not view.offer_open and view.draft is None and view.pending is None
    assert [t.content for t in llm.calls[2]] == [CONFIDENTIAL_QUERY]  # model never sees it
    service.send_message(sid, "How many sick days do I get?")
    later = " ".join(t.content for t in llm.calls[3])
    assert "comments about my body" not in later and WITHHELD in later  # withheld afterwards
    assert ticketing.created == []


def test_an_indirect_disclosure_the_classifier_only_hints_at_is_routed_confidentially(
    retriever: Retriever,
) -> None:
    service, _, _, sid = make(
        retriever,
        intent("knowledge_base_question", domain="hr", sensitive=True),
        screen("uncertain"),  # AC-E2: unsure, so the confidential route
        CHANNELS,
    )

    reply = service.send_message(
        sid, "I don't feel comfortable around my team lead after what happened at the offsite."
    )

    assert reply.text.startswith(CONFIDENTIAL_LEAD)
    assert not service.session_view(sid).offer_open


def test_sensitive_words_reach_the_hr_screen_even_when_the_classifier_misses_them(
    retriever: Retriever,
) -> None:
    service, _, _, sid = make(
        retriever,
        intent("out_of_scope"),  # the classifier got it wrong
        screen("sensitive_disclosure"),
        CHANNELS,
    )

    reply = service.send_message(sid, "Someone keeps sending me inappropriate messages on chat.")

    assert reply.text.startswith(CONFIDENTIAL_LEAD)


def test_a_policy_question_about_harassment_gets_a_normal_cited_answer(
    retriever: Retriever,
) -> None:
    service, llm, _, sid = make(
        retriever,
        intent("knowledge_base_question", domain="hr"),
        screen("policy_question", "What is the anti-harassment policy?"),
        generated("anti-harassment policy", "answered", "Harassment is never acceptable."),
    )

    reply = service.send_message(sid, "What is the anti-harassment policy?")

    assert CONFIDENTIAL_LEAD not in reply.text and cited(reply) == {"AG-HR-02"}
    assert len(llm.calls) == 3  # screened once, not twice


def test_a_disclosure_during_an_open_draft_never_reaches_the_draft_or_the_ticket(
    retriever: Retriever,
) -> None:
    service, _, ticketing, sid = open_it_draft(
        retriever,
        intent("draft_edit", domain="hr", sensitive=True),
        screen("sensitive_disclosure"),
        CHANNELS,
    )
    before = service.session_view(sid).draft
    assert before is not None

    reply = service.send_message(sid, "Also, my lead has been harassing me over this. Add that.")

    assert reply.text.startswith(CONFIDENTIAL_LEAD)
    after = service.session_view(sid).draft
    assert after == before  # unchanged: same version, same description
    service.confirm_draft(sid, before.draft_id, before.version)
    assert len(ticketing.created) == 1
    assert "harass" not in ticketing.created[0].description.lower()


def test_a_routine_issue_the_classifier_mislabels_is_cleared_by_the_hr_screen(
    retriever: Retriever,
) -> None:
    service, llm, _, sid = make(
        retriever,
        intent("sensitive_disclosure", domain="hr", sensitive=True),  # seen live: a noisy label
        screen("routine_issue"),
        screen("routine_issue"),  # the second look, told about the disagreement
        generated(
            "salary short", "partially_answered", "Check your payslip, then contact payroll."
        ),
    )

    reply = service.send_message(sid, "My salary was short this month.")

    assert CONFIDENTIAL_LEAD not in reply.text and cited(reply) == {"AG-PAY-01"}
    assert service.session_view(sid).offer_open  # AC-E5: the normal ticket path
    assert RECHECK_NOTE not in llm.instructions[1] and llm.instructions[2].endswith(RECHECK_NOTE)


@pytest.mark.parametrize("second_look", ["sensitive_disclosure", "uncertain"])
def test_an_indirect_disclosure_the_first_screen_misses_is_confidential_after_a_second_look(
    retriever: Retriever, second_look: str
) -> None:
    message = "Since the offsite I dread my one-to-ones with my manager. Is my leave approved?"
    assert not has_sensitive_terms(message)  # the classifier and screen disagree; no keywords
    service, _, ticketing, sid = make(
        retriever,
        intent("sensitive_disclosure", domain="hr", sensitive=True),
        screen("routine_issue"),
        screen(second_look),
        CHANNELS,
    )

    reply = service.send_message(sid, message)

    assert reply.text.startswith(CONFIDENTIAL_LEAD)
    assert not service.session_view(sid).offer_open and ticketing.created == []


def test_a_disagreement_during_an_open_draft_is_settled_conservatively(
    retriever: Retriever,
) -> None:
    message = "Add that I'd rather not be in meetings alone with my lead anymore."
    assert not has_sensitive_terms(message)
    service, _, ticketing, sid = open_it_draft(
        retriever,
        intent("sensitive_disclosure", domain="hr", sensitive=True),
        screen("policy_question"),
        screen("uncertain"),
        CHANNELS,
    )
    before = service.session_view(sid).draft
    assert before is not None

    reply = service.send_message(sid, message)

    assert reply.text.startswith(CONFIDENTIAL_LEAD)
    assert service.session_view(sid).draft == before
    service.confirm_draft(sid, before.draft_id, before.version)
    assert "alone" not in ticketing.created[0].description


def test_a_screen_that_agrees_with_the_classifier_needs_no_second_look(
    retriever: Retriever,
) -> None:
    service, llm, _, sid = make(
        retriever,
        intent("sensitive_disclosure", domain="hr", sensitive=True),
        screen("sensitive_disclosure"),
        CHANNELS,
    )

    service.send_message(sid, "Since the offsite I dread my one-to-ones with my manager.")

    assert not any(RECHECK_NOTE in i for i in llm.instructions)


def test_a_labelled_disclosure_with_sensitive_words_stays_confidential_whatever_the_screen(
    retriever: Retriever,
) -> None:
    service, _, _, sid = make(
        retriever,
        intent("sensitive_disclosure", domain="hr", sensitive=True),
        screen("routine_issue"),  # the two signals disagree: when in doubt, confidential
        CHANNELS,
    )

    reply = service.send_message(sid, "My manager harassed me at the team dinner.")

    assert reply.text.startswith(CONFIDENTIAL_LEAD)


def test_a_retry_that_only_finds_a_clarifying_question_is_not_used() -> None:
    nothing = GroundedAnswer(NO_INFORMATION, "unanswered", "no_evidence", (), (), ())
    vague = GroundedAnswer("Which topic do you mean?", None, "clarification", (), ("c1",), ())

    class Answers:
        def __init__(self) -> None:
            self.queries: list[str] = []

        def answer(self, conversation: Any, query: str, task: Any, *, prefer: Any) -> Any:
            self.queries.append(query)
            return nothing if len(self.queries) == 1 else vague

    answers = Answers()
    result = answer_in_domain(
        answers,  # type: ignore[arg-type]
        [Turn(role="employee", content="Is there free parking at the office?")],
        "Is there free parking at the office?",
        ("HR",),
        alternative="What are NovaTech's commuting benefits?",
    )

    assert result is nothing  # "no information" plus an offer, not a vague clarification
    assert answers.queries == [
        "Is there free parking at the office?",
        "What are NovaTech's commuting benefits?",
    ]


def test_a_ticket_asked_for_right_after_a_disclosure_is_declined(retriever: Retriever) -> None:
    service, _, ticketing, sid = make(
        retriever,
        intent("sensitive_disclosure", domain="hr", sensitive=True),
        screen("sensitive_disclosure"),
        CHANNELS,
        intent("ticket_request", topic="previous_topic"),
        CHANNELS,
    )
    service.send_message(sid, "A colleague keeps touching me and I want it to stop.")

    reply = service.send_message(sid, "Can you raise a ticket about it?")

    assert reply.text.startswith(CONFIDENTIAL_NO_TICKET)
    view = service.session_view(sid)
    assert view.pending is None and view.draft is None and ticketing.created == []


def test_a_disclosure_in_passing_is_withheld_from_a_later_it_ticket(retriever: Retriever) -> None:
    service, llm, _, sid = make(
        retriever,
        intent("ticket_request", domain="it", topic="new_problem", sensitive=True),
        screen("sensitive_disclosure"),
        CHANNELS,
        intent("ticket_request", domain="it", topic="new_problem"),
        triage("problem_report", explicit=True, device="laptop"),
        PROPOSAL,
    )
    service.send_message(sid, "My laptop screen cracked after my manager threw it at me.")

    service.send_message(sid, "Please raise a ticket for my cracked laptop screen.")
    service.send_message(sid, JANE)

    writer_saw = " ".join(t.content for t in llm.calls[-1])
    assert "threw it at me" not in writer_saw and WITHHELD in writer_saw
    assert service.session_view(sid).draft is not None


def test_a_disclosure_inside_the_reply_to_the_email_question_is_still_screened(
    retriever: Retriever,
) -> None:
    service, _, _, sid = make(
        retriever,
        intent("ticket_request", domain="it", topic="new_problem"),
        triage("problem_report", explicit=True),
        intent("email_provided", sensitive=True),  # not skipped: it has sensitive words
        screen("sensitive_disclosure"),
        CHANNELS,
    )
    service.send_message(sid, "Please raise a ticket: my laptop won't turn on.")

    reply = service.send_message(sid, f"{JANE}. Also my lead keeps bullying me.")

    assert reply.text.startswith(CONFIDENTIAL_LEAD)
    assert service.session_view(sid).draft is None


def test_an_indirect_disclosure_with_the_email_is_classified_and_screened(
    retriever: Retriever,
) -> None:
    message = f"{JANE}. Also my manager keeps touching me and I want it to stop."
    assert not has_sensitive_terms(message)  # only the model can catch this one
    service, llm, ticketing, sid = make(
        retriever,
        intent("ticket_request", domain="it", topic="new_problem"),
        triage("problem_report", explicit=True),
        intent("email_provided", domain="hr", sensitive=True),
        screen("sensitive_disclosure"),
        CHANNELS,
    )
    service.send_message(sid, "Please raise a ticket: my laptop won't turn on.")

    reply = service.send_message(sid, message)

    assert reply.text.startswith(CONFIDENTIAL_LEAD)
    assert service.session_view(sid).draft is None and ticketing.created == []
    assert all("touching" not in t.content for call in llm.calls[-1:] for t in call)


def test_the_email_with_a_few_more_words_still_completes_the_draft(retriever: Retriever) -> None:
    service, _, _, sid = make(
        retriever,
        intent("ticket_request", domain="it", topic="new_problem"),
        triage("problem_report", explicit=True),
        intent("email_provided", domain="it"),  # classified, since it isn't just the email
        PROPOSAL,
    )
    service.send_message(sid, "Please raise a ticket: my laptop won't turn on.")

    service.send_message(sid, f"{JANE}, it's the one I use for everything at work since March")

    draft = service.session_view(sid).draft
    assert draft is not None and draft.email == JANE


def test_an_indirect_disclosure_during_an_open_draft_relies_on_the_classifier_hint(
    retriever: Retriever,
) -> None:
    message = "Please also add that I don't feel safe around my lead after what he did."
    assert not has_sensitive_terms(message)
    service, _, ticketing, sid = open_it_draft(
        retriever,
        intent("draft_edit", domain="hr", sensitive=True),
        screen("sensitive_disclosure"),
        CHANNELS,
    )
    before = service.session_view(sid).draft
    assert before is not None

    reply = service.send_message(sid, message)

    assert reply.text.startswith(CONFIDENTIAL_LEAD)
    assert service.session_view(sid).draft == before
    service.confirm_draft(sid, before.draft_id, before.version)
    assert "safe around" not in ticketing.created[0].description


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (JANE, True),
        (f"Sure, my email is {JANE}, thanks!", True),
        (f"It\N{RIGHT SINGLE QUOTATION MARK}s {JANE}", True),
        (f"{JANE} or jane@other.example", True),
        (f"{JANE}. Also my manager keeps touching me.", False),
        (f"{JANE}, and the laptop is still dead", False),
    ],
)
def test_only_a_bare_email_reply_skips_the_classifier(message: str, expected: bool) -> None:
    assert only_an_email(message) is expected


# --- Safety Emergencies (ticket 18) -------------------------------------------------------------


def test_a_safety_emergency_gets_the_fixed_response_even_with_the_model_down(
    retriever: Retriever,
) -> None:
    service, llm, _, sid = make(retriever)  # no scripted outputs: any model call would fail

    reply = service.send_message(sid, "I don't feel safe and I might hurt myself.")

    assert reply.text == SAFETY_RESPONSE
    assert llm.calls == []  # the pre-screen runs before any model call


def test_a_safety_emergency_the_pre_screen_misses_is_caught_by_the_classifier(
    retriever: Retriever,
) -> None:
    service, _, _, sid = make(retriever, intent("safety_emergency"))

    reply = service.send_message(sid, "Please help, my colleague collapsed and isn't moving.")

    assert reply.text == SAFETY_RESPONSE


def test_a_safety_emergency_during_an_open_draft_comes_first_and_leaves_the_draft(
    retriever: Retriever,
) -> None:
    service, _, _, sid = open_it_draft(retriever)
    before = service.session_view(sid).draft

    reply = service.send_message(sid, "There's a fire in the building!")

    assert reply.text == SAFETY_RESPONSE
    assert service.session_view(sid).draft == before


def test_the_safety_response_is_the_approved_text_word_for_word() -> None:
    lines = SAFETY_FILE.read_text(encoding="utf-8").splitlines()
    quoted = [line[1:].strip() for line in lines if line.startswith(">")]
    approved = "\n".join(quoted).replace("\n\n", "\0").replace("\n", " ").replace("\0", "\n\n")

    assert approved == SAFETY_RESPONSE


@pytest.mark.parametrize(
    ("message", "emergency"),
    [
        ("I want to end my life", True),
        ("He is threatening to hurt me", True),
        ("How do I kill a frozen process?", False),
        ("When is the fire drill?", False),
        ("My laptop is not charging", False),
    ],
)
def test_the_safety_pre_screen_matches_risk_phrases_not_ordinary_words(
    message: str, emergency: bool
) -> None:
    assert is_safety_emergency(message) is emergency


def test_sensitive_words_only_ask_for_the_screen() -> None:
    assert has_sensitive_terms("What is the anti-harassment policy?")  # screened, then answered
    assert not has_sensitive_terms("My salary was short this month.")


# --- mixed questions and multi-turn context -----------------------------------------------------


def test_a_mixed_question_is_answered_by_both_agents_from_their_own_guides(
    retriever: Retriever, events: pytest.LogCaptureFixture
) -> None:
    service, _, _, sid = make(
        retriever,
        intent(
            "knowledge_base_question",
            domain="mixed",
            sub=[("it", "How do I connect to the VPN?"), ("hr", "How many sick days do I get?")],
        ),
        generated("connect to the VPN", "answered", "Open the VPN client and sign in."),
        generated("sick days", "answered", "You get 8 days of sick leave per leave year."),
    )

    reply = service.send_message(
        sid, "How do I connect to the VPN, and how many sick days do I get?"
    )

    assert "VPN client" in reply.text and "8 days of sick leave" in reply.text
    assert cited(reply) == {"AG-IT-01", "AG-HR-01"}
    assert not service.session_view(sid).offer_open
    assert last_turn(events)["agent"] == "mixed"


def test_a_mixed_question_with_an_unanswered_part_names_it_and_offers_a_ticket(
    retriever: Retriever,
) -> None:
    service, _, _, sid = make(
        retriever,
        intent(
            "knowledge_base_question",
            domain="mixed",
            sub=[("it", "How do I connect to the VPN?"), ("hr", "Is there a gym at the office?")],
        ),
        generated("connect to the VPN", "answered", "Open the VPN client and sign in."),
        generated("gym at the office", "unanswered", ""),
    )

    reply = service.send_message(
        sid, "How do I connect to the VPN, and is there a gym at the office?"
    )

    assert "VPN client" in reply.text and "Is there a gym at the office?" in reply.text
    assert service.session_view(sid).offer_open


def test_a_follow_up_stays_with_the_agent_that_answered(
    retriever: Retriever, events: pytest.LogCaptureFixture
) -> None:
    service, _, _, sid = make(
        retriever,
        intent("knowledge_base_question", domain="hr"),
        screen("policy_question", "How many sick days do I get?"),
        generated("sick days", "answered", "You get 8 days of sick leave per leave year."),
        intent(  # the classifier couldn't place its domain, but resolves the question
            "knowledge_base_question", domain="none", query="How do I request time off?"
        ),
        screen("policy_question", "How do I request time off?"),
        generated("request time off", "answered", "Request it in the HR portal."),
    )
    service.send_message(sid, "How many sick days do I get?")

    reply = service.send_message(sid, "And how do I request it?")

    assert cited(reply) == {"AG-HR-01"}
    assert last_turn(events)["agent"] == "hr"


# --- the feature flag and domain-aware retrieval --------------------------------------------


def test_with_the_agents_off_a_question_takes_the_single_answer_path(
    retriever: Retriever, events: pytest.LogCaptureFixture
) -> None:
    service, llm, _, sid = make(
        retriever,
        intent("knowledge_base_question", domain="it"),
        generated("connect to the VPN", "answered", "Open the VPN client and sign in."),
        agents=False,
    )

    reply = service.send_message(sid, "How do I connect to the VPN?")

    assert cited(reply) == {"AG-IT-01"} and len(llm.calls) == 2  # no triage
    assert last_turn(events)["agent"] is None


def test_preferring_a_category_keeps_its_chunks_and_a_few_from_elsewhere(
    retriever: Retriever,
) -> None:
    hits = retriever.search(
        "How many sick days do I get and how do I connect to the VPN?", prefer=("IT",)
    )

    categories = [h.chunk.category for h in hits]
    assert "IT" in categories
    assert categories.count("HR") <= CROSS_DOMAIN_EXTRAS
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["answered", "answered"], "answered"),
        (["answered", "unanswered"], "partially_answered"),
        (["partially_answered", "answered"], "partially_answered"),
        (["unanswered", None], "unanswered"),
    ],
)
def test_mixed_answer_coverage_is_combined_conservatively(
    statuses: list[Any], expected: str
) -> None:
    assert merged_coverage(statuses) == expected
