"""A Knowledge Base that doesn't mention something hasn't banned it (ADR-0003, 2026-11-05).

Offline. HR-G02 is the case that made this necessary: a reply said unused earned leave can be
carried forward "but not encashed", every Citation was valid, and no document says that.
"""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from smartdesk.answering import presentation
from smartdesk.answering.engine import (
    GENERATION_INSTRUCTIONS,
    OVERVIEW_INSTRUCTIONS,
    SELF_SERVICE_INSTRUCTIONS,
    SELF_SERVICE_OVERVIEW_INSTRUCTIONS,
    AnswerEngine,
)
from smartdesk.answering.negative_claims import _sentences, is_unsupported, remove_unsupported
from smartdesk.app.service import ApplicationService
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder, ScriptedLLM
from smartdesk.retrieval.index import (
    Retriever,
    build_index,
    expectations_for,
    load_chunks,
    open_index,
)
from smartdesk.retrieval.vector_store import ScoredChunk

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "kb"
KB_QUESTION = {
    "intent": "knowledge_base_question",
    "search_query": "",
    "ticket_topic": "none",
    "domain": "none",
    "sub_questions": [],
    "sensitive": False,
}
HR_G02 = "How many sick days do I get, and can I encash unused earned leave?"

SICK_LEAVE = "Employees get 8 days of sick leave per leave year."
EARNED_LEAVE = "Unused earned leave can be carried forward, up to a maximum balance of 30 days."
SCOPE_NOTE = (
    "It covers casual, sick and earned leave. It does not cover sabbaticals or leave encashment."
)
EXPENSES = (
    "Claims are made in PeopleHub within 30 days of the expense, with a receipt over INR 500."
)
VPN = "NovaConnect supports Windows 11, macOS 14 or later, and Ubuntu 22.04 or later."
HELPDESK = "Contact the IT helpdesk for VPN support before you travel."


# --- claims that nothing supports ------------------------------------------------------------


@pytest.mark.parametrize(
    ("sentence", "passages"),
    [
        ("Unused earned leave can be carried forward, but not encashed.", [EARNED_LEAVE]),
        ("You cannot encash unused earned leave.", [EARNED_LEAVE, SICK_LEAVE]),
        ("No, encashment isn't available.", [EARNED_LEAVE]),
        ("No, you can't encash it.", [EARNED_LEAVE]),
        ("Leave can't be encashed because the policy doesn't cover it.", [EARNED_LEAVE]),
        ("Encashment of leave is prohibited.", [EARNED_LEAVE]),
        ("Sabbaticals are not allowed.", [SICK_LEAVE]),
        ("NovaTech doesn't reimburse gym memberships.", [EXPENSES]),
        ("There is no parking at the office.", [HELPDESK]),
        ("Relocation costs aren't covered.", [EXPENSES]),
        ("Your flight can't be claimed.", [EXPENSES]),
        ("The VPN isn't supported on Chromebooks.", [VPN, HELPDESK]),
        ("Working from another country is not permitted.", [HELPDESK]),
        ("You aren't eligible for unpaid leave.", [SICK_LEAVE]),
    ],
)
def test_an_unsupported_negative_claim_is_caught(sentence: str, passages: list[str]) -> None:
    assert is_unsupported(sentence, passages)


@pytest.mark.parametrize(
    "sentence",
    [
        "Encashment is not allowed.",
        "You can't encash leave.",
        "Sabbaticals aren't available.",
    ],
)
def test_a_scope_note_is_silence_not_a_ban(sentence: str) -> None:
    assert is_unsupported(sentence, [SCOPE_NOTE])


def test_no_saying_the_passages_are_silent_is_still_a_no() -> None:
    assert is_unsupported("No, the passages do not mention encashing leave.", [EARNED_LEAVE])


# --- real prohibitions in the Knowledge Base must survive -------------------------------------


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        (
            "Never share your password with anyone, including IT staff.",
            "Never share your password with anyone, including IT staff. "
            "The IT helpdesk will never ask for it.",
        ),
        (
            "You must not share your password with IT staff.",
            "Never share your password with anyone, including IT staff.",
        ),
        (
            "Rejected claims can't be resubmitted unchanged.",
            "Check the reason in PeopleHub. Rejected claims can't be resubmitted unchanged.",
        ),
        (
            "You can't resubmit a rejected claim unchanged.",
            "Rejected claims can't be resubmitted unchanged.",
        ),
        (
            "Payroll can't give tax advice.",
            "NovaTech payroll can't give tax advice. Consider consulting a qualified tax adviser.",
        ),
        (
            "Passwords don't expire on a schedule.",
            "NovaTech passwords **don't expire on a schedule**, so you won't be forced to change.",
        ),
        (
            "An old notification can't be used.",
            "Sign-in requests expire after 60 seconds, so an old notification can't be used.",
        ),
        (
            "You can't reuse any of your last 10 passwords.",
            "Can I reuse an old password?\n\nNot one of your last 10 passwords. "
            "Choose a new passphrase of at least 14 characters.",
        ),
    ],
)
def test_an_explicit_prohibition_in_the_passage_is_kept(sentence: str, passage: str) -> None:
    assert not is_unsupported(sentence, [passage])


FORM_124 = (
    "PeopleHub generates your declaration form from what you enter. From **tax year 2026-27**, the "
    "employee's statement of claims to the employer under the Income-tax Act, 2025 is **Form 124** "
    "(it replaces **Form 12BB**). You don't need to fill in the form separately."
)
HRBP = (
    "For **serious grievances, including concerns about your manager**, contact your **HR business "
    "partner** at **hrbp@novatech.example**.\n\n- **Is it anonymous?** No.\n- **Who sees the "
    "details?** NovaTech's policy is that your HRBP shares grievance details only with the people "
    "who need them to look into and resolve the concern."
)


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("Therefore, you do not need Form 12BB.", FORM_124),
        ("Therefore, you no longer need Form 12BB.", FORM_124),
        (
            "However, this is not anonymous as HRBP will share details with those needed to "
            "resolve the concern.",
            HRBP,
        ),
    ],
)
def test_correct_claims_wrongly_removed_in_live_runs_are_kept(sentence: str, passage: str) -> None:
    """Live runs, 2026-11-05: a leading "Therefore" or "However" was taken as the subject."""
    assert not is_unsupported(sentence, [passage])


def test_a_correct_no_backed_by_a_replacement_rule_is_kept() -> None:
    """PAY-Q08 on saved runs: Form 124 replaces Form 12BB, so "you don't need Form 12BB" is true."""
    passage = (
        "From tax year 2026-27, the statement of claims is Form 124, which replaces Form 12BB."
    )

    assert not is_unsupported("No, you do not need Form 12BB.", [passage])


@pytest.mark.parametrize(
    "sentence",
    [
        "If you can't complete the reset, contact the IT helpdesk.",
        "If your laptop doesn't start, raise a ticket.",
        "Submit the claim no later than 30 days after the expense.",
        "You may take no more than 8 weeks before the delivery date.",
        "This applies not only at the office but at client sites.",
        "You get 8 days of sick leave per leave year.",
        "The passages don't mention encashment.",
        "The knowledge base doesn't specify a rule for this.",
        "Encashment isn't mentioned in the documents.",
    ],
)
def test_sentences_that_ban_nothing_are_left_alone(sentence: str) -> None:
    assert not is_unsupported(sentence, [SICK_LEAVE])


def test_repeating_a_scope_note_is_honest_but_inventing_one_is_not() -> None:
    assert not is_unsupported("The leave policy does not cover encashment.", [SCOPE_NOTE])
    assert is_unsupported("The leave policy does not cover encashment.", [SICK_LEAVE])


def test_every_sentence_in_the_knowledge_base_supports_itself() -> None:
    """If this fails, a true statement copied from the Knowledge Base would be removed."""
    _, chunks = load_chunks(ROOT / "knowledge-base" / "documents", ChunkingConfig())

    flagged = [
        (chunk.chunk_id, sentence)
        for chunk in chunks
        for sentence in _sentences(chunk.text)
        if is_unsupported(sentence, [chunk.text])
    ]

    assert flagged == []


# --- removal -------------------------------------------------------------------------------


def test_removal_keeps_the_supported_sentences() -> None:
    text, removed = remove_unsupported(
        "You can carry it forward. You can't encash it. The balance can reach 30 days.",
        [EARNED_LEAVE],
    )

    assert text == "You can carry it forward. The balance can reach 30 days."
    assert removed == 1


def test_a_bare_no_needs_support_from_the_question_or_another_sentence() -> None:
    assert remove_unsupported("No.", [EARNED_LEAVE], "can I encash unused earned leave") == ("", 1)
    kept = "No. Your last 5 passwords are blocked and can't be reused."
    passage = "Your last 5 passwords are blocked and can't be reused."
    assert remove_unsupported(kept, [passage], "can I use an old one") == (kept, 0)


# --- through the Application Service ----------------------------------------------------------


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    opened = open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=5)
    yield opened
    opened.close()


def part(question: str, status: str, answer: str, labels: list[str]) -> dict[str, object]:
    return {"question_part": question, "status": status, "answer": answer, "passage_labels": labels}


def send(retriever: Retriever, message: str, *components: dict[str, object]):  # type: ignore[no-untyped-def]
    model_output = {
        "needs_clarification": False,
        "clarification_labels": [],
        "components": list(components),
    }
    llm = ScriptedLLM([KB_QUESTION, model_output])
    service = ApplicationService(llm=llm, answers=AnswerEngine(llm, retriever, min_score=0.2))
    session = service.start_session()
    return service.send_message(session, message), service.session_view(session)


class FixedPassages:
    """Returns real fixture Chunks with chosen text, since the fixtures state no prohibitions."""

    def __init__(self, retriever: Retriever, query: str, *texts: str) -> None:
        hits = retriever.search(query)[: len(texts)]
        self._hits = [
            replace(hit, chunk=hit.chunk.model_copy(update={"text": text}), score=0.9)
            for hit, text in zip(hits, texts, strict=True)
        ]

    def search(self, query: str) -> list[ScoredChunk]:
        return list(self._hits)

    def close(self) -> None:
        pass


def send_with(searcher: FixedPassages, message: str, *components: dict[str, object]):  # type: ignore[no-untyped-def]
    model_output = {
        "needs_clarification": False,
        "clarification_labels": [],
        "components": list(components),
    }
    llm = ScriptedLLM([KB_QUESTION, model_output])
    service = ApplicationService(llm=llm, answers=AnswerEngine(llm, searcher, min_score=0.2))
    session = service.start_session()
    return service.send_message(session, message), service.session_view(session)


def test_hr_g02_answers_the_covered_part_says_the_rest_is_not_specified_and_offers(
    retriever: Retriever,
) -> None:
    reply, view = send(
        retriever,
        HR_G02,
        part("How many sick days do I get", "answered", "You get 8 days of sick leave.", ["P1"]),
        part(
            "can I encash unused earned leave",
            "answered",
            "Unused earned leave can be carried forward, but not encashed.",
            ["P1"],
        ),
    )

    assert "You get 8 days of sick leave." in reply.text
    assert "not encashed" not in reply.text
    assert "I couldn't find information in the NovaTech knowledge base about" in reply.text
    assert '"can i encash unused earned leave"' in reply.text.lower()
    assert presentation.NOT_SPECIFIED in reply.text
    assert view.offer_open


def test_a_part_with_a_supported_sentence_left_becomes_partial_and_keeps_its_citation(
    retriever: Retriever,
) -> None:
    reply, view = send(
        retriever,
        HR_G02,
        part(
            "can I encash unused earned leave",
            "answered",
            "You get eight days. You can't encash unused earned leave.",
            ["P1"],
        ),
    )

    assert "You get eight days." in reply.text
    assert "can't encash" not in reply.text
    assert "only partly covers" in reply.text
    assert reply.citations
    assert view.offer_open


def test_when_nothing_is_left_the_reply_is_fixed_wording_with_an_offer_and_no_citation(
    retriever: Retriever,
) -> None:
    reply, view = send(
        retriever,
        "Can I encash unused earned leave?",
        part(
            "Can I encash unused earned leave",
            "answered",
            "No, you can't encash unused earned leave.",
            ["P1"],
        ),
    )

    assert reply.text.startswith(f"{presentation.NO_INFORMATION} {presentation.NOT_SPECIFIED}")
    assert reply.citations == ()
    assert view.offer_open


def test_a_prohibition_the_cited_passage_states_stays_fully_answered(retriever: Retriever) -> None:
    message = "Can I resubmit a rejected claim?"
    claim = "Rejected claims can't be resubmitted unchanged."
    searcher = FixedPassages(retriever, "password", f"Check the reason. {claim}")

    reply, view = send_with(searcher, message, part(message, "answered", claim, ["P1"]))

    assert claim in reply.text
    assert presentation.NOT_SPECIFIED not in reply.text
    assert "only partly covers" not in reply.text
    assert reply.citations
    assert not view.offer_open


def test_support_in_a_passage_the_part_did_not_cite_does_not_count(retriever: Retriever) -> None:
    message = "Can I resubmit a rejected claim?"
    claim = "Rejected claims can't be resubmitted unchanged."
    searcher = FixedPassages(retriever, "password", claim, "Claims are made in PeopleHub.")

    reply, view = send_with(searcher, message, part(message, "answered", claim, ["P2"]))

    assert claim not in reply.text
    assert view.offer_open


def test_silence_is_not_a_no_in_every_answer_prompt() -> None:
    for instructions in (
        GENERATION_INSTRUCTIONS,
        SELF_SERVICE_INSTRUCTIONS,
        OVERVIEW_INSTRUCTIONS,
        SELF_SERVICE_OVERVIEW_INSTRUCTIONS,
    ):
        rule = " ".join(instructions.split())
        assert "Silence is not a no." in rule
        assert "State a restriction only when a passage explicitly states it" in rule
        assert "means the document is silent, not that the answer is no" in rule
