"""Offline prompt-contract and workflow regressions; no live model behaviour is inferred."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from smartdesk.answering.engine import (
    GENERATION_INSTRUCTIONS,
    OVERVIEW_INSTRUCTIONS,
    SELF_SERVICE_INSTRUCTIONS,
    SELF_SERVICE_OVERVIEW_INSTRUCTIONS,
    AnswerEngine,
)
from smartdesk.app.service import ApplicationService
from smartdesk.kb.chunking import chunk_document
from smartdesk.kb.documents import parse_document
from smartdesk.llm.fake import ScriptedLLM
from smartdesk.retrieval.vector_store import ScoredChunk

ROOT = Path(__file__).parents[1] / "knowledge-base" / "documents"
POLICY = (
    "If you complete your joining form in PeopleHub at least 5 working days before your joining "
    "date, your laptop is issued on your first day. Otherwise, it is issued within 3 working "
    "days of joining."
)


class PolicySearch:
    """Supply a real policy passage; isolate coverage from retrieval variability."""

    def search(self, query: str, prefer: Sequence[str] | None = None) -> list[ScoredChunk]:
        path = ROOT / "onboarding" / "ON-02-laptop-equipment-accounts.md"
        chunks = chunk_document(parse_document(path, ROOT))
        chunk = next(c for c in chunks if c.section_path == ("When you get your laptop",))
        return [ScoredChunk(chunk, 0.95)]

    def close(self) -> None:
        pass


@pytest.mark.parametrize(
    "instructions",
    [
        GENERATION_INSTRUCTIONS,
        OVERVIEW_INSTRUCTIONS,
        SELF_SERVICE_INSTRUCTIONS,
        SELF_SERVICE_OVERVIEW_INSTRUCTIONS,
    ],
)
def test_every_generation_path_distinguishes_conditions_from_missing_information(
    instructions: str,
) -> None:
    assert "A conditional policy is a complete answer" in instructions
    assert "not knowing which branch" in instructions
    assert "reported unresolved problem" in instructions
    assert "Never claim to" in instructions


@pytest.mark.parametrize(
    ("question", "components", "offer"),
    [
        (
            "When do I get my laptop?",
            [("When do I get my laptop", "answered", POLICY, ["P1"])],
            False,
        ),
        (
            "When do I get my laptop, and can I choose a Chromebook?",
            [
                ("When do I get my laptop", "answered", POLICY, ["P1"]),
                ("can I choose a Chromebook", "unanswered", "", []),
            ],
            True,
        ),
        (
            "Do you reimburse my home printer?",
            [("Do you reimburse my home printer", "unanswered", "", [])],
            True,
        ),
        (
            "I joined four working days ago and still haven't received my laptop.",
            [("still haven't received my laptop", "partially_answered", POLICY, ["P1"])],
            True,
        ),
        # A model that still labels a cited policy partial must not be blindly upgraded by code.
        (
            "When do I get my laptop?",
            [("When do I get my laptop", "partially_answered", POLICY, ["P1"])],
            True,
        ),
        # A full-status claim with an invented citation must still fail closed.
        (
            "When do I get my laptop?",
            [("When do I get my laptop", "answered", POLICY, ["P99"])],
            True,
        ),
    ],
)
def test_policy_coverage_and_real_gaps_through_hr_agent(
    question: str,
    components: list[tuple[str, str, str, list[str]]],
    offer: bool,
) -> None:
    llm = ScriptedLLM(
        [
            {
                "intent": "knowledge_base_question",
                "search_query": question,
                "ticket_topic": "none",
                "domain": "hr",
                "sub_questions": [],
                "sensitive": False,
            },
            {"kind": "policy_question", "search_query": question, "alternative_query": ""},
            {
                "needs_clarification": False,
                "clarification_labels": [],
                "components": [
                    {
                        "question_part": part,
                        "status": status,
                        "answer": text,
                        "passage_labels": labels,
                    }
                    for part, status, text, labels in components
                ],
            },
        ]
    )
    service = ApplicationService(
        llm=llm, answers=AnswerEngine(llm, PolicySearch(), min_score=0.35), agents=True
    )
    session = service.start_session()
    reply = service.send_message(session, question)
    assert service.session_view(session).offer_open is offer
    assert ("Would you like me to create" in reply.text) is offer
    assert service.session_view(session).draft is None
    if not offer:
        assert POLICY in reply.text
        assert "only partly covers" not in reply.text
        assert len(reply.citations) == 1
    assert "A conditional policy is a complete answer" in llm.instructions[-1]
