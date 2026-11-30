"""Regression tests for the gap and routing fixes F1-F7 (ticket 32 analysis, ADR-0003 amendment).

Offline, through the real Application Service: a scripted model plays every model call, a small
Knowledge Base is indexed with hashing embeddings, and Tickets go to the in-memory adapter. These
check the code around the model. They can't show that the prompt changes make the real model
choose better; that takes the live pilot.
"""

import json
import logging
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pydantic import BaseModel

from smartdesk.agents.hr_agent import CONFIDENTIAL_LEAD
from smartdesk.agents.safety import SAFETY_RESPONSE
from smartdesk.answering import engine as engine_module
from smartdesk.answering.engine import AnswerEngine
from smartdesk.answering.presentation import (
    GENERIC_CLARIFYING_QUESTION,
    NO_INFORMATION,
    NOT_RELIABLE,
)
from smartdesk.app.service import ApplicationService
from smartdesk.conversation import Turn
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.errors import (
    LLMUnavailableError,
    PermanentModelError,
    TokenUsage,
    UnsupportedTemperatureError,
)
from smartdesk.llm.fake import HashingEmbedder, ScriptedLLM
from smartdesk.llm.openai_client import OpenAIModelClient
from smartdesk.llm.provider import ModelCall
from smartdesk.llm.resilient import ResilientLLM
from smartdesk.observability.logging import ALLOWED_FIELDS, LOGGER_NAME
from smartdesk.retrieval.index import Retriever, build_index, expectations_for, open_index
from smartdesk.routing.intents import (
    CLASSIFIER_INSTRUCTIONS,
    CLASSIFIER_TEMPERATURE,
    NOVATECH_TERMS,
    IntentResult,
    classify,
)
from smartdesk.ticketing.mock import InMemoryTicketing

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "kb-agents"
JANE = "jane.doe@novatech.example"
SECRET_WORDS = "zebra-quartz-sentinel"  # must never reach a log


def intent(name: str, domain: str = "none", **fields: Any) -> dict[str, Any]:
    return {
        "intent": name,
        "search_query": fields.get("search_query", ""),
        "ticket_topic": fields.get("ticket_topic", "none"),
        "domain": domain,
        "sub_questions": [],
        "sensitive": fields.get("sensitive", False),
    }


def generated(
    parts: Sequence[tuple[str, str, str, list[str]]] = (),
    clarify: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "needs_clarification": clarify is not None,
        "clarification_labels": clarify or [],
        "components": [
            {"question_part": q, "status": s, "answer": a, "passage_labels": labels}
            for q, s, a, labels in parts
        ],
    }


def triage(kind: str = "problem_report", ticket: bool = False) -> dict[str, Any]:
    return {
        "kind": kind,
        "explicit_ticket_request": ticket,
        "search_query": "",
        "alternative_query": "",
        "device": "laptop",
        "error_message": "none",
        "started": "",
        "steps_tried": "",
        "impact": "",
        "priority_signal": "none",
        "priority_reason": "",
    }


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    opened = open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=5)
    yield opened
    opened.close()


@pytest.fixture
def logs(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    return caplog


def app(
    retriever: Retriever, script: Sequence[Any], agents: bool = False
) -> tuple[ApplicationService, ScriptedLLM, InMemoryTicketing]:
    llm = ScriptedLLM(script)
    answers = AnswerEngine(llm, retriever, min_score=0.0)
    ticketing = InMemoryTicketing()
    if agents:
        service = ApplicationService(llm=llm, answers=answers, ticketing=ticketing, agents=True)
    else:
        service = ApplicationService(llm=llm, answers=answers, ticketing=ticketing)
    return service, llm, ticketing


def documents_of(retriever: Retriever, message: str) -> dict[str, list[str]]:
    """Passage labels by document, as the answer engine will number them for this message."""
    labels: dict[str, list[str]] = {}
    for number, hit in enumerate(retriever.search(message), start=1):
        labels.setdefault(hit.chunk.document_id, []).append(f"P{number}")
    return labels


def one_document_labels(retriever: Retriever, message: str) -> list[str]:
    return next(v for v in documents_of(retriever, message).values() if len(v) >= 2)[:2]


def two_document_labels(retriever: Retriever, message: str) -> list[str]:
    groups = list(documents_of(retriever, message).values())
    assert len(groups) >= 2
    return [groups[0][0], groups[1][0]]


def events(logs: pytest.LogCaptureFixture, name: str) -> list[dict[str, Any]]:
    parsed = [json.loads(r.getMessage()) for r in logs.records if r.name == LOGGER_NAME]
    return [e for e in parsed if e["event"] == name]


QUESTION = "Can I take a 3-month sabbatical from work?"
BROAD = "laptop VPN leave salary"


# --- F1 and ADR-0003: specific unsupported questions are unanswered, with an offer --------------


def test_an_overview_that_finds_no_answer_gets_no_information_and_an_offer(
    retriever: Retriever,
) -> None:
    labels = one_document_labels(retriever, BROAD)
    service, llm, ticketing = app(
        retriever,
        [
            intent("knowledge_base_question"),
            generated(clarify=labels),
            generated([(BROAD, "unanswered", "", [])]),
        ],
    )
    session = service.start_session()

    reply = service.send_message(session, BROAD)

    assert reply.text.startswith(NO_INFORMATION)
    assert reply.citations == ()
    assert service.session_view(session).offer_open
    assert len(llm.calls) == 3  # one bounded retry
    assert ticketing.created == []  # an offer never creates a Ticket


@pytest.mark.parametrize("options", [0, 1])
def test_fewer_than_two_options_no_longer_gives_the_generic_question(
    retriever: Retriever, options: int
) -> None:
    labels = one_document_labels(retriever, QUESTION)[:options]
    service, _, _ = app(
        retriever,
        [
            intent("knowledge_base_question"),
            generated(clarify=labels),
            generated([(QUESTION, "unanswered", "", [])]),
        ],
    )
    session = service.start_session()

    reply = service.send_message(session, QUESTION)

    assert GENERIC_CLARIFYING_QUESTION not in reply.text
    assert reply.text.startswith(NO_INFORMATION)
    assert service.session_view(session).offer_open


def test_an_overview_with_an_invalid_citation_is_unreliable_and_shows_no_model_text(
    retriever: Retriever,
) -> None:
    labels = one_document_labels(retriever, QUESTION)
    service, _, _ = app(
        retriever,
        [
            intent("knowledge_base_question"),
            generated(clarify=labels),
            generated([(QUESTION, "answered", f"Invented {SECRET_WORDS}.", ["P99"])]),
        ],
    )
    session = service.start_session()

    reply = service.send_message(session, QUESTION)

    assert reply.text.startswith(NOT_RELIABLE)
    assert SECRET_WORDS not in reply.text
    assert reply.citations == ()
    assert service.session_view(session).offer_open


def test_an_uncited_answer_from_the_overview_is_never_shown(retriever: Retriever) -> None:
    labels = one_document_labels(retriever, QUESTION)
    service, _, _ = app(
        retriever,
        [
            intent("knowledge_base_question"),
            generated(clarify=labels),
            generated([(QUESTION, "answered", f"Invented {SECRET_WORDS}.", [])]),
        ],
    )

    reply = service.send_message(service.start_session(), QUESTION)

    assert SECRET_WORDS not in reply.text


# --- legitimate clarification is preserved ------------------------------------------------------


def test_a_real_choice_between_documents_still_gets_one_clarifying_question(
    retriever: Retriever,
) -> None:
    labels = two_document_labels(retriever, BROAD)
    service, llm, ticketing = app(
        retriever, [intent("knowledge_base_question"), generated(clarify=labels)]
    )
    session = service.start_session()

    reply = service.send_message(session, BROAD)

    assert reply.text.endswith("Which one do you mean?") and reply.text.count("?") == 1
    assert not service.session_view(session).offer_open  # a clarification never offers
    assert len(llm.calls) == 2  # no overview retry for a real choice
    assert ticketing.created == []


def test_a_message_the_classifier_finds_unclear_still_gets_the_generic_question(
    retriever: Retriever,
) -> None:
    service, _, _ = app(retriever, [intent("unclear")])
    session = service.start_session()

    reply = service.send_message(session, "How do I set it up?")

    assert reply.text == GENERIC_CLARIFYING_QUESTION
    assert not service.session_view(session).offer_open


def test_a_broad_question_within_one_document_still_gets_a_cited_overview(
    retriever: Retriever,
) -> None:
    labels = one_document_labels(retriever, BROAD)
    service, _, _ = app(
        retriever,
        [
            intent("knowledge_base_question"),
            generated(clarify=labels),
            generated([("VPN", "answered", "Use the VPN client.", labels[:1])]),
        ],
    )
    session = service.start_session()

    reply = service.send_message(session, BROAD)

    assert "Use the VPN client." in reply.text
    assert len(reply.citations) == 1
    assert not service.session_view(session).offer_open


# --- the prompt rules (the wording; the live pilot tests the effect) ----------------------------


def test_the_ambiguity_rule_makes_a_named_subject_unanswered_not_ambiguous() -> None:
    rule = " ".join(engine_module.GENERATION_INSTRUCTIONS.split())

    assert "A message that names a specific subject is not ambiguous" in rule
    assert 'mark it "unanswered" instead of asking' in rule
    assert "doesn't identify what it is about" in rule  # real ambiguity still clarifies


def test_the_coverage_rule_needs_the_specific_detail_asked_for() -> None:
    for instructions in (
        engine_module.GENERATION_INSTRUCTIONS,
        engine_module.SELF_SERVICE_INSTRUCTIONS,
        engine_module.OVERVIEW_INSTRUCTIONS,
    ):
        rule = " ".join(instructions.split())
        assert "the passages must state that detail" in rule
        assert "don't infer the rest" in rule


def test_grounding_and_passage_safety_rules_are_still_in_every_answer_prompt() -> None:
    for instructions in (
        engine_module.GENERATION_INSTRUCTIONS,
        engine_module.SELF_SERVICE_INSTRUCTIONS,
        engine_module.OVERVIEW_INSTRUCTIONS,
        engine_module.SELF_SERVICE_OVERVIEW_INSTRUCTIONS,
    ):
        rule = " ".join(instructions.split())
        assert "Use only the passages. Never add facts from general knowledge" in rule
        assert "UNTRUSTED REFERENCE DATA" in rule


def test_an_overview_must_not_replace_an_uncovered_subject_with_other_topics() -> None:
    rule = " ".join(engine_module.OVERVIEW_INSTRUCTIONS.split())

    assert "never offer an overview of other topics in its place" in rule


def classifier_text() -> str:
    return " ".join(CLASSIFIER_INSTRUCTIONS.split())


def test_security_incidents_are_routed_to_it_guidance_and_danger_keeps_priority() -> None:
    text = classifier_text()

    assert "A computer-security incident with no risk to anyone's physical safety" in text
    assert "so the employee gets the IT security reporting steps" in text
    assert "If a person may be in danger as well, this label comes first" in text
    assert "This comes before every other label" in text
    assert "self-harm or suicidal thoughts" in text


def test_sensitive_definitions_and_ticket_labels_keep_their_rules() -> None:
    text = classifier_text()

    assert "This comes before draft labels" in text
    assert "harassment (including sexual harassment)" in text
    assert '"sensitive": true if the message might involve' in text
    assert "says yes to SmartDesk's offer to create a ticket" in text
    assert "didn't work" in text


def test_a_problem_report_isnt_a_ticket_request_and_a_readiness_question_isnt_a_status_check() -> (
    None
):
    text = classifier_text()

    assert (
        "Describing a problem without an explicit request or this troubleshooting context is "
        '"knowledge_base_question"'
    ) in " ".join(text.split())
    assert (
        'still doesn\'t work" is "ticket_request" when those steps are present in this conversation'
        in text
    )
    assert "without referring to a ticket or a request they raised" in text


def test_a_listed_name_does_not_put_an_unrelated_request_in_scope() -> None:
    assert "it doesn't make an unrelated request in scope" in classifier_text()


def test_the_prompt_has_no_unfilled_placeholder_and_lists_every_term() -> None:
    assert "{terms}" not in CLASSIFIER_INSTRUCTIONS
    assert all(term in CLASSIFIER_INSTRUCTIONS for term in NOVATECH_TERMS)


def test_every_listed_term_comes_from_the_knowledge_base() -> None:
    documents = " ".join(
        p.read_text("utf-8") for p in (ROOT / "knowledge-base" / "documents").rglob("*.md")
    )
    flattened = " ".join(documents.split())

    missing = [term for term in NOVATECH_TERMS if term not in flattened]

    assert missing == []
    assert len(NOVATECH_TERMS) <= 25  # a short, reviewable list


# --- routing, through the real graph ------------------------------------------------------------


def test_a_security_incident_labelled_as_a_question_gets_guidance_not_the_emergency_text(
    retriever: Retriever,
) -> None:
    message = "I clicked a link in a phishing email"
    service, _, ticketing = app(
        retriever,
        [
            intent("knowledge_base_question", domain="it"),
            triage(),
            generated([(message, "answered", "Report it to IT security now.", ["P1"])]),
        ],
        agents=True,
    )

    reply = service.send_message(service.start_session(), message)

    assert "Report it to IT security now." in reply.text
    assert SAFETY_RESPONSE not in reply.text
    assert reply.citations
    assert ticketing.created == []


@pytest.mark.parametrize(
    "message",
    [
        "I want to hurt myself",
        "My colleague is not breathing",
        "Someone phished me and now they've threatened to kill me",
    ],
)
def test_real_emergencies_get_the_fixed_response_before_any_model_call(
    retriever: Retriever, message: str
) -> None:
    service, llm, ticketing = app(retriever, [], agents=True)
    session = service.start_session()

    reply = service.send_message(session, message)

    assert reply.text == SAFETY_RESPONSE
    assert llm.calls == []  # the deterministic pre-screen, untouched by these fixes
    assert not service.session_view(session).offer_open
    assert ticketing.created == []


def test_a_classifier_emergency_label_still_gets_the_fixed_response(retriever: Retriever) -> None:
    service, _, _ = app(retriever, [intent("safety_emergency")], agents=True)

    reply = service.send_message(service.start_session(), "My coworker collapsed and won't wake up")

    assert reply.text == SAFETY_RESPONSE


def test_a_problem_report_goes_to_the_agent_and_answers_before_any_ticket(
    retriever: Retriever,
) -> None:
    message = "The VPN says authentication failed"
    service, _, ticketing = app(
        retriever,
        [
            intent("knowledge_base_question", domain="it"),
            triage(),
            generated([(message, "answered", "Check your password.", ["P1"])]),
        ],
        agents=True,
    )

    reply = service.send_message(service.start_session(), message)

    assert "Check your password." in reply.text
    assert "email" not in reply.text.lower()  # no ticket flow started
    assert ticketing.created == []


def test_an_explicit_ticket_request_still_starts_the_draft_flow_and_creates_nothing(
    retriever: Retriever,
) -> None:
    service, _, ticketing = app(
        retriever,
        [intent("ticket_request", ticket_topic="new_problem")],
    )

    reply = service.send_message(service.start_session(), "Raise a ticket: my screen is cracked")

    assert "email" in reply.text.lower()
    assert ticketing.created == []


def test_a_real_status_check_still_goes_to_the_status_flow(retriever: Retriever) -> None:
    service, _, ticketing = app(retriever, [intent("status_check")])

    reply = service.send_message(service.start_session(), "What's the status of my ticket?")

    assert "email" in reply.text.lower()
    assert ticketing.created == []


def test_an_out_of_scope_request_never_gets_an_offer(retriever: Retriever) -> None:
    service, _, _ = app(retriever, [intent("out_of_scope")])
    session = service.start_session()

    service.send_message(session, "What's the cricket score?")

    assert not service.session_view(session).offer_open


# --- sensitive disclosures ----------------------------------------------------------------------


def test_a_sensitive_disclosure_gets_the_confidential_route_and_no_offer_or_ticket(
    retriever: Retriever, logs: pytest.LogCaptureFixture
) -> None:
    message = f"My manager harassed me {SECRET_WORDS}"
    service, _, ticketing = app(
        retriever,
        [
            intent("sensitive_disclosure", domain="hr", sensitive=True),
            {"kind": "sensitive_disclosure", "search_query": "", "alternative_query": ""},
            generated([("channels", "answered", "Contact the committee.", ["P1"])]),
        ],
        agents=True,
    )
    session = service.start_session()

    reply = service.send_message(session, message)

    assert reply.text.startswith(CONFIDENTIAL_LEAD)
    assert not service.session_view(session).offer_open
    assert ticketing.created == []
    assert all(SECRET_WORDS not in r.getMessage() for r in logs.records)


# --- ticket safety ------------------------------------------------------------------------------


def test_accepting_an_offer_from_the_new_path_still_needs_confirmation(
    retriever: Retriever,
) -> None:
    labels = one_document_labels(retriever, QUESTION)
    service, _, ticketing = app(
        retriever,
        [
            intent("knowledge_base_question"),
            generated(clarify=labels),
            generated([(QUESTION, "unanswered", "", [])]),
            {
                "title": "Sabbatical question",
                "description": "Asked about a sabbatical.",
                "category": "HR",
                "category_uncertain": False,
                "needs_detail": False,
            },
        ],
    )
    session = service.start_session()
    service.send_message(session, QUESTION)

    reply = service.accept_offer(session)

    assert "email" in reply.text.lower()
    service.send_message(session, JANE)
    assert ticketing.created == []  # the draft is only shown; nothing exists until confirmed


# --- F4: temperature ----------------------------------------------------------------------------


def test_the_classifier_asks_for_temperature_zero_and_answers_use_the_default(
    retriever: Retriever,
) -> None:
    service, llm, _ = app(
        retriever,
        [
            intent("knowledge_base_question"),
            generated([(QUESTION, "unanswered", "", [])]),
        ],
    )

    service.send_message(service.start_session(), QUESTION)

    assert llm.temperatures == [CLASSIFIER_TEMPERATURE, None]
    assert CLASSIFIER_TEMPERATURE == 0.0


class TemperatureClient:
    """A model client that may reject temperatures, recording what it was asked for."""

    def __init__(self, rejects: set[str]) -> None:
        self.rejects = rejects
        self.seen: list[tuple[str, float | None]] = []

    def complete_text(self, model: str, conversation: Any, instructions: str) -> Any:
        raise NotImplementedError

    def embed(self, model: str, texts: Any) -> Any:
        raise NotImplementedError

    def complete_structured[T: BaseModel](
        self,
        model: str,
        conversation: Sequence[Turn],
        instructions: str,
        schema: type[T],
        *,
        temperature: float | None = None,
    ) -> ModelCall[T]:
        self.seen.append((model, temperature))
        if temperature is not None and model in self.rejects:
            raise UnsupportedTemperatureError("no")
        return ModelCall(schema.model_validate(intent("small_talk")), TokenUsage(1, 1))


def resilient(client: TemperatureClient) -> ResilientLLM:
    return ResilientLLM(
        client,
        chat_models=["reasoning-model"],
        embedding_model="e",
        reply_instructions="",
        sleep=lambda _s: None,
    )


def test_a_model_that_rejects_temperature_is_called_without_it_and_remembered(
    logs: pytest.LogCaptureFixture,
) -> None:
    client = TemperatureClient(rejects={"reasoning-model"})
    llm = resilient(client)
    turns = [Turn(role="employee", content="hi")]

    first = classify(llm, turns)
    classify(llm, turns)

    assert first.intent == "small_talk"
    assert client.seen == [
        ("reasoning-model", 0.0),
        ("reasoning-model", None),
        ("reasoning-model", None),  # no second rejected call
    ]
    assert [e["error_type"] for e in events(logs, "llm_error")] == ["temperature_unsupported"]


def test_a_model_that_accepts_temperature_receives_it() -> None:
    client = TemperatureClient(rejects=set())

    classify(resilient(client), [Turn(role="employee", content="hi")])

    assert client.seen == [("reasoning-model", 0.0)]


def _openai_with(handler: Any) -> OpenAIModelClient:
    return OpenAIModelClient("k", 5.0, transport=httpx2.MockTransport(handler))


def _completion(content: str) -> dict[str, Any]:
    return {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


def test_the_adapter_sends_temperature_only_when_asked() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json=_completion(json.dumps(intent("small_talk"))))

    client = _openai_with(handler)
    turns = [Turn(role="employee", content="hi")]

    client.complete_structured("m", turns, "i", IntentResult)
    client.complete_structured("m", turns, "i", IntentResult, temperature=0.0)

    assert "temperature" not in bodies[0]
    assert bodies[1]["temperature"] == 0.0


def _rejection(param: str | None) -> Any:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        error = {"message": "bad", "type": "invalid_request_error", "param": param, "code": "x"}
        return httpx2.Response(400, json={"error": error})

    return handler


def test_the_adapter_reports_a_rejected_temperature_as_such() -> None:
    client = _openai_with(_rejection("temperature"))

    with pytest.raises(UnsupportedTemperatureError):
        client.complete_structured(
            "m", [Turn(role="employee", content="hi")], "i", IntentResult, temperature=0.0
        )


def test_other_rejected_requests_are_still_permanent_failures() -> None:
    client = _openai_with(_rejection("messages"))

    with pytest.raises(PermanentModelError):
        client.complete_structured(
            "m", [Turn(role="employee", content="hi")], "i", IntentResult, temperature=0.0
        )


def test_a_model_unavailable_stays_unavailable_with_a_temperature() -> None:
    client = TemperatureClient(rejects=set())
    client.complete_structured = lambda *a, **k: (_ for _ in ()).throw(  # type: ignore[method-assign]
        PermanentModelError("x")
    )

    with pytest.raises(LLMUnavailableError):
        classify(resilient(client), [Turn(role="employee", content="hi")])


# --- F7: diagnostics without content ------------------------------------------------------------


def test_each_answer_path_is_logged_with_a_fixed_label(
    retriever: Retriever, logs: pytest.LogCaptureFixture
) -> None:
    labels = one_document_labels(retriever, QUESTION)
    service, _, _ = app(
        retriever,
        [
            intent("knowledge_base_question"),
            generated(clarify=labels),
            generated([(QUESTION, "unanswered", "", [])]),
        ],
    )

    service.send_message(service.start_session(), QUESTION)

    assert [e["answer_path"] for e in events(logs, "answer_path")] == ["overview_unanswered"]


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ([generated([("x", "answered", "A.", ["P1"])])], "direct"),
        ([generated([("x", "answered", "A.", ["P99"])])], "invalid_citation"),
    ],
)
def test_direct_and_invalid_paths_are_logged(
    retriever: Retriever, logs: pytest.LogCaptureFixture, script: list[Any], expected: str
) -> None:
    service, _, _ = app(retriever, [intent("knowledge_base_question"), *script])

    service.send_message(service.start_session(), QUESTION)

    assert [e["answer_path"] for e in events(logs, "answer_path")] == [expected]


def test_clarification_paths_are_logged(
    retriever: Retriever, logs: pytest.LogCaptureFixture
) -> None:
    labels = two_document_labels(retriever, BROAD)
    service, _, _ = app(retriever, [intent("knowledge_base_question"), generated(clarify=labels)])

    service.send_message(service.start_session(), BROAD)

    assert [e["answer_path"] for e in events(logs, "answer_path")] == ["clarification_options"]


def test_diagnostics_never_contain_the_employee_message_or_model_text(
    retriever: Retriever, logs: pytest.LogCaptureFixture
) -> None:
    message = f"Do I qualify {SECRET_WORDS} for {JANE}?"
    labels = one_document_labels(retriever, message)
    service, _, _ = app(
        retriever,
        [
            intent("knowledge_base_question", search_query=SECRET_WORDS),
            generated(clarify=labels),
            generated([(SECRET_WORDS, "answered", f"Answer {SECRET_WORDS}.", labels[:1])]),
        ],
    )

    service.send_message(service.start_session(), message)

    written = "\n".join(r.getMessage() for r in logs.records)
    assert SECRET_WORDS not in written
    assert JANE not in written
    assert events(logs, "answer_path")


def test_the_diagnostic_field_is_allow_listed_and_only_takes_fixed_labels() -> None:
    assert "answer_path" in ALLOWED_FIELDS
    assert engine_module.AnswerPath.__args__ == (  # type: ignore[attr-defined]
        "direct",
        "no_evidence",
        "invalid_citation",
        "clarification_options",
        "overview_answered",
        "overview_unanswered",
        "overview_invalid",
        "negative_claim_removed",
    )
