"""Partial Answers that name uncovered parts safely, overviews, and clarifying questions.

Ticket 16, at the Application Service seam (and the routing outcome for ticket 17). No
model-written text may reach the Employee without a Citation: uncovered parts are named only by
quoting the Employee's own words, and clarifying questions are built by code from retrieved
passage metadata.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from smartdesk.answering.engine import AnswerEngine
from smartdesk.app.service import ApplicationService
from smartdesk.conversation import Turn
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder, ScriptedLLM
from smartdesk.retrieval.index import Retriever, build_index, expectations_for, open_index
from smartdesk.routing.intents import IntentResult
from smartdesk.routing.responders import TurnContext, responders

FIXTURES = Path(__file__).parent / "fixtures" / "kb"
MIN_SCORE = 0.2
KB_QUESTION = {
    "intent": "knowledge_base_question",
    "search_query": "",
    "ticket_topic": "none",
    "domain": "none",
    "sub_questions": [],
    "sensitive": False,
}


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    opened = open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=5)
    yield opened
    opened.close()


def generated(
    components: list[tuple[str, str, str, list[str]]],
    needs_clarification: bool = False,
    clarification_labels: list[str] | None = None,
) -> dict[str, object]:
    return {
        "needs_clarification": needs_clarification,
        "clarification_labels": clarification_labels or [],
        "components": [
            {"question_part": part, "status": status, "answer": text, "passage_labels": labels}
            for part, status, text, labels in components
        ],
    }


def reply_to(retriever: Retriever, message: str, model_output: dict[str, object]):
    llm = ScriptedLLM([KB_QUESTION, model_output])
    service = ApplicationService(llm=llm, answers=AnswerEngine(llm, retriever, min_score=MIN_SCORE))
    return service.send_message(service.start_session(), message)


QUESTION = "How many sick days do I get, and can I encash unused earned leave?"


def labels_across_documents(retriever: Retriever, message: str) -> list[str]:
    """One passage label per distinct document, as the engine will number them for `message`."""
    labels: dict[str, str] = {}
    for i, hit in enumerate(retriever.search(message), start=1):
        labels.setdefault(hit.chunk.document_id, f"P{i}")
    assert len(labels) >= 2, "fixture retrieval should span two documents"
    return list(labels.values())


# --- naming uncovered parts ------------------------------------------------------------------


def test_an_uncovered_part_is_named_by_quoting_the_employees_own_words(
    retriever: Retriever,
) -> None:
    reply = reply_to(
        retriever,
        QUESTION,
        generated(
            [
                ("How many sick days do I get", "answered", "You get eight days.", ["P1"]),
                ("can I encash unused earned leave", "unanswered", "", []),
            ]
        ),
    )

    assert "You get eight days." in reply.text
    assert "I couldn't find information in the NovaTech knowledge base about" in reply.text
    assert '"can i encash unused earned leave"' in reply.text.lower()


def test_a_part_name_that_is_not_the_employees_words_is_never_shown(
    retriever: Retriever,
) -> None:
    reply = reply_to(
        retriever,
        QUESTION,
        generated(
            [
                ("sick days", "answered", "You get eight days.", ["P1"]),
                ("leave encashment, which HR pays at 50%", "unanswered", "", []),
            ]
        ),
    )

    assert "50%" not in reply.text
    assert "Part of your question isn't covered by the NovaTech knowledge base." in reply.text


def test_a_partially_answered_part_says_it_is_only_partly_covered(retriever: Retriever) -> None:
    reply = reply_to(
        retriever,
        "Can I carry forward earned leave?",
        generated(
            [("carry forward earned leave", "partially_answered", "Yes, up to a limit.", ["P1"])]
        ),
    )

    assert "Yes, up to a limit." in reply.text
    assert 'only partly covers "carry forward earned leave"' in reply.text


def test_known_unknown_and_partly_known_parts_are_kept_distinct(retriever: Retriever) -> None:
    reply = reply_to(
        retriever,
        "How many sick days do I get, can earned leave carry forward, and what about parking?",
        generated(
            [
                ("How many sick days do I get", "answered", "Eight days.", ["P1"]),
                ("can earned leave carry forward", "partially_answered", "Up to a limit.", ["P2"]),
                ("what about parking", "unanswered", "", []),
            ]
        ),
    )

    paragraphs = reply.text.split("\n\n")
    assert paragraphs[0] == "Eight days."
    assert paragraphs[1].startswith("Up to a limit.") and "only partly covers" in paragraphs[1]
    assert paragraphs[2].endswith('about "what about parking".')


# --- broad questions: overview with Citations ------------------------------------------------


def test_a_broad_question_gets_an_overview_citing_each_option(retriever: Retriever) -> None:
    reply = reply_to(
        retriever,
        "What is the leave policy?",
        generated(
            [
                ("sick leave", "answered", "Sick leave: eight days a year.", ["P1"]),
                ("earned leave", "answered", "Earned leave accrues monthly.", ["P2"]),
            ]
        ),
    )

    assert "Sick leave: eight days a year." in reply.text
    assert "Earned leave accrues monthly." in reply.text
    assert len(reply.citations) == 2


# --- ambiguous questions: one clarifying question, built by code -----------------------------


def test_an_ambiguous_question_gets_one_clarifying_question_built_from_the_passages(
    retriever: Retriever,
) -> None:
    message = "How do I set up the app?"
    reply = reply_to(
        retriever,
        message,
        generated(
            [],
            needs_clarification=True,
            clarification_labels=labels_across_documents(retriever, message),
        ),
    )

    assert reply.text.count("?") == 1
    assert reply.citations == ()
    assert "Which one do you mean?" in reply.text


def test_a_clarification_with_only_one_option_is_not_a_real_ambiguity(
    retriever: Retriever,
) -> None:
    reply = reply_to(
        retriever,
        "How do I reset my password?",
        generated(
            [("How do I reset my password", "answered", "Use the portal.", ["P1"])],
            needs_clarification=True,
            clarification_labels=["P1"],
        ),
    )

    assert "Use the portal." in reply.text


def test_a_clarification_pointing_at_passages_that_were_not_retrieved_is_rejected(
    retriever: Retriever,
) -> None:
    reply = reply_to(
        retriever,
        "How do I set up the app?",
        generated([], needs_clarification=True, clarification_labels=["P1", "P42"]),
    )

    assert "couldn't find a reliable answer" in reply.text


# --- coverage and outcome are exposed to routing (for ticket 17) -----------------------------


def _routed(retriever: Retriever, model_output: dict[str, object]):
    llm = ScriptedLLM([model_output])
    routes = responders(llm, AnswerEngine(llm, retriever, min_score=MIN_SCORE))
    conversation = [Turn(role="employee", content=QUESTION)]
    result = IntentResult(
        intent="knowledge_base_question",
        search_query="",
        ticket_topic="none",
        domain="none",
        sub_questions=[],
        sensitive=False,
    )
    return routes["knowledge_base_question"](TurnContext(conversation, result))


def test_routing_receives_partial_coverage(retriever: Retriever) -> None:
    outcome = _routed(
        retriever,
        generated(
            [
                ("How many sick days do I get", "answered", "Eight days.", ["P1"]),
                ("can I encash unused earned leave", "unanswered", "", []),
            ]
        ),
    )

    assert (outcome.answer_coverage, outcome.outcome) == ("partially_answered", "answered")


def test_routing_can_tell_a_clarification_from_an_unanswered_question(
    retriever: Retriever,
) -> None:
    outcome = _routed(
        retriever,
        generated(
            [],
            needs_clarification=True,
            clarification_labels=labels_across_documents(retriever, QUESTION),
        ),
    )

    assert outcome.outcome == "clarification"


# --- regressions found in the real run --------------------------------------------------------


def test_options_from_a_single_document_never_trigger_a_clarifying_question(
    retriever: Retriever,
) -> None:
    # The fixture's leave chunks all come from one document (FX-HR-01): an overview case.
    hits = retriever.search("sick leave earned leave")
    leave_labels = [
        f"P{i}" for i, h in enumerate(hits, start=1) if h.chunk.document_id == "FX-HR-01"
    ]
    assert len(leave_labels) >= 2

    reply = reply_to(
        retriever,
        "sick leave earned leave",
        generated(
            [("sick leave", "answered", "Eight days of sick leave.", [leave_labels[0]])],
            needs_clarification=True,
            clarification_labels=leave_labels,
        ),
    )

    assert "Which one do you mean?" not in reply.text
    assert "Eight days of sick leave." in reply.text


def test_passage_labels_never_appear_in_the_displayed_answer(retriever: Retriever) -> None:
    reply = reply_to(
        retriever,
        "How do I reset my password?",
        generated(
            [
                (
                    "reset my password",
                    "answered",
                    "Use the portal (P1). Then sign in [P1, P2].",
                    ["P1"],
                )
            ]
        ),
    )

    assert "P1" not in reply.text and "P2" not in reply.text
    assert reply.text.startswith("Use the portal. Then sign in.")


def test_a_quoted_part_keeps_the_employees_original_casing(retriever: Retriever) -> None:
    reply = reply_to(
        retriever,
        "How many sick days, and can I encash unused earned leave?",
        generated(
            [
                ("how many sick days", "answered", "Eight days.", ["P1"]),
                ("can i encash unused earned leave", "unanswered", "", []),
            ]
        ),
    )

    assert '"can I encash unused earned leave"' in reply.text


# --- ambiguity within one document: one bounded overview retry, then a clarifying question ---


def labels_within_one_document(retriever: Retriever, message: str) -> list[str]:
    hits = retriever.search(message)
    first = hits[0].chunk.document_id
    labels = [f"P{i}" for i, h in enumerate(hits, start=1) if h.chunk.document_id == first]
    assert len(labels) >= 2, "fixture retrieval should give several chunks of one document"
    return labels


def test_same_document_ambiguity_gets_an_overview_from_one_retry(retriever: Retriever) -> None:
    message = "sick leave earned leave"
    labels = labels_within_one_document(retriever, message)
    llm = ScriptedLLM(
        [
            KB_QUESTION,
            generated([], needs_clarification=True, clarification_labels=labels),
            generated(
                [
                    ("sick leave", "answered", "Sick leave: eight days.", [labels[0]]),
                    ("earned leave", "answered", "Earned leave accrues monthly.", [labels[1]]),
                ]
            ),
        ]
    )
    service = ApplicationService(llm=llm, answers=AnswerEngine(llm, retriever, min_score=MIN_SCORE))

    reply = service.send_message(service.start_session(), message)

    assert "Sick leave: eight days." in reply.text and "Earned leave accrues monthly." in reply.text
    assert len(reply.citations) == 2
    assert len(llm.calls) == 3  # classifier, first attempt, exactly one retry
    assert "Do not ask for clarification" in llm.instructions[2]


def test_an_overview_retry_that_finds_no_answer_is_unanswered_with_an_offer(
    retriever: Retriever,
) -> None:
    message = "Can I encash my unused leave?"
    labels = labels_within_one_document(retriever, message)
    llm = ScriptedLLM(
        [
            KB_QUESTION,
            generated([], needs_clarification=True, clarification_labels=labels),
            generated([(message, "unanswered", "", [])]),  # the retry finds no answer
        ]
    )
    service = ApplicationService(llm=llm, answers=AnswerEngine(llm, retriever, min_score=MIN_SCORE))
    session = service.start_session()

    reply = service.send_message(session, message)

    assert "don't have information" in reply.text
    assert "Which one do you mean?" not in reply.text
    assert reply.citations == ()
    assert service.session_view(session).offer_open
    assert len(llm.calls) == 3  # no further retries


# --- clarification never leads to an Escalation offer ----------------------------------------


def test_clarifications_never_trigger_an_escalation_offer(retriever: Retriever) -> None:
    from smartdesk.routing.responders import needs_escalation_offer

    engine_clarification = _routed(
        retriever,
        generated(
            [],
            needs_clarification=True,
            clarification_labels=labels_across_documents(retriever, QUESTION),
        ),
    )
    llm = ScriptedLLM([])
    routes = responders(llm, AnswerEngine(llm, retriever, min_score=MIN_SCORE))
    classifier_clarification = routes["unclear"](
        TurnContext(
            [Turn(role="employee", content="it doesn't work")],
            IntentResult(
                intent="unclear",
                search_query="",
                ticket_topic="none",
                domain="none",
                sub_questions=[],
                sensitive=False,
            ),
        )
    )

    for outcome in (engine_clarification, classifier_clarification):
        assert outcome.outcome == "clarification"
        assert outcome.answer_coverage is None
        assert not needs_escalation_offer(outcome)


def test_only_unanswered_and_partial_knowledge_base_answers_trigger_an_escalation_offer(
    retriever: Retriever,
) -> None:
    from smartdesk.routing.responders import needs_escalation_offer

    partial = _routed(
        retriever,
        generated(
            [
                ("How many sick days do I get", "answered", "Eight days.", ["P1"]),
                ("can I encash unused earned leave", "unanswered", "", []),
            ]
        ),
    )
    answered = _routed(retriever, generated([("How many sick days", "answered", "Eight.", ["P1"])]))
    unanswered = _routed(retriever, generated([("encash", "unanswered", "", [])]))

    assert needs_escalation_offer(partial)
    assert needs_escalation_offer(unanswered)
    assert not needs_escalation_offer(answered)


# --- other edge cases -------------------------------------------------------------------------


def test_an_answer_that_is_only_a_label_artifact_is_treated_as_unanswered(
    retriever: Retriever,
) -> None:
    reply = reply_to(
        retriever,
        "How do I reset my password?",
        generated([("reset my password", "answered", "(P1)", ["P1"])]),
    )

    assert "don't have information" in reply.text
    assert reply.citations == ()


def test_clarification_options_are_ignored_when_no_clarification_was_requested(
    retriever: Retriever,
) -> None:
    reply = reply_to(
        retriever,
        "How do I reset my password?",
        generated(
            [("reset my password", "answered", "Use the portal.", ["P1"])],
            needs_clarification=False,
            clarification_labels=["P42"],  # stray, unrequested: must not reject the answer
        ),
    )

    assert "Use the portal." in reply.text


def test_an_unnamed_gap_is_stated_once_however_many_parts_it_covers(retriever: Retriever) -> None:
    reply = reply_to(
        retriever,
        QUESTION,
        generated(
            [
                ("How many sick days do I get", "answered", "Eight days.", ["P1"]),
                ("something invented one", "unanswered", "", []),
                ("something invented two", "unanswered", "", []),
            ]
        ),
    )

    assert reply.text.count("Part of your question isn't covered") == 1
