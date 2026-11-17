"""Offline formatting contracts and Markdown preservation, not live-model quality tests."""

import pytest

from smartdesk.answering.engine import (
    GENERATION_INSTRUCTIONS,
    OVERVIEW_INSTRUCTIONS,
    SELF_SERVICE_INSTRUCTIONS,
    SELF_SERVICE_OVERVIEW_INSTRUCTIONS,
    AnswerEngine,
)
from smartdesk.conversation import Turn
from smartdesk.kb.chunking import Chunk
from smartdesk.llm.fake import ScriptedLLM
from smartdesk.retrieval.vector_store import ScoredChunk


class Search:
    def search(self, query: str) -> list[ScoredChunk]:
        chunk = Chunk(
            chunk_id="TEST#policy",
            document_id="TEST",
            title="Test guide",
            section_path=("Policy",),
            domain="IT Support",
            category="IT",
            version="1.0",
            effective_date="2026-01-01",
            source_path="test.md",
            content_hash="test",
            text=(
                "Complete the form early for day-one issue. Otherwise, issue is within three days."
            ),
        )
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
def test_all_generation_paths_request_appropriate_grounded_formatting(instructions: str) -> None:
    assert "numbered steps in the documented" in instructions
    assert "each condition or fact on its own line" in instructions
    assert "simple single-fact answer" in instructions
    assert "Formatting must never change facts" in instructions
    assert "4-6 useful lines in the overall" in instructions
    assert "This is a guide, not a quota" in instructions


@pytest.mark.parametrize(
    "text",
    [
        "Issue timing:\n\n- **Day one:** Complete the form early.\n"
        "- **Otherwise:** Within three days.",
        "Complete the form:\n\n1. Open the form.\n2. Submit the form.",
        "Within three days.",
    ],
)
def test_markdown_is_preserved_without_changing_coverage_or_citations(text: str) -> None:
    model = ScriptedLLM(
        [
            {
                "needs_clarification": False,
                "clarification_labels": [],
                "components": [
                    {
                        "question_part": "When is it issued",
                        "status": "answered",
                        "answer": text,
                        "passage_labels": ["P1"],
                    }
                ],
            }
        ]
    )
    result = AnswerEngine(model, Search(), min_score=0.35).answer(
        [Turn("employee", "When is it issued?")]
    )
    assert result.text == text
    assert result.coverage == "answered"
    assert result.cited_chunk_ids == ("TEST#policy",)


def test_missing_information_starts_a_separate_paragraph_after_a_partial_list() -> None:
    text = "Timing:\n\n- **Day one:** Complete the form early."
    model = ScriptedLLM(
        [
            {
                "needs_clarification": False,
                "clarification_labels": [],
                "components": [
                    {
                        "question_part": "When is it issued",
                        "status": "partially_answered",
                        "answer": text,
                        "passage_labels": ["P1"],
                    }
                ],
            }
        ]
    )
    result = AnswerEngine(model, Search(), min_score=0.35).answer(
        [Turn("employee", "When is it issued?")]
    )
    assert result.coverage == "partially_answered"
    assert result.text.startswith(text + "\n\n")
    assert result.unresolved_parts
