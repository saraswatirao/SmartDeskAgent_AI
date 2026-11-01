"""Citation validation and Answer Coverage rules (ADR-0003), tested as plain modules."""

import pytest

from smartdesk.answering.coverage import compute_coverage
from smartdesk.answering.models import AnswerComponent, AnswerStatus, StructuredAnswer
from smartdesk.answering.validation import validate_answer

LABELS = {"P1", "P2"}


def component(status: AnswerStatus, labels: list[str], text: str = "text") -> AnswerComponent:
    return AnswerComponent(question_part="part", status=status, answer=text, passage_labels=labels)


def validated(*components: AnswerComponent) -> list[AnswerComponent] | None:
    structured = StructuredAnswer(
        components=list(components), needs_clarification=False, clarification_labels=[]
    )
    return validate_answer(structured, LABELS)


def test_valid_references_are_kept() -> None:
    result = validated(component("answered", ["P1", "P2"]))

    assert result is not None
    assert (result[0].status, result[0].passage_labels) == ("answered", ["P1", "P2"])


def test_any_reference_outside_the_retrieved_passages_invalidates_the_whole_answer() -> None:
    assert validated(component("answered", ["P1"]), component("answered", ["P7"])) is None


def test_an_answered_component_without_references_becomes_unanswered() -> None:
    result = validated(component("answered", []))

    assert result is not None and result[0].status == "unanswered"


def test_an_answered_component_with_blank_text_becomes_unanswered() -> None:
    result = validated(component("partially_answered", ["P1"], text="  "))

    assert result is not None and result[0].status == "unanswered"
    assert result[0].passage_labels == []


def test_references_on_an_unanswered_component_are_dropped() -> None:
    result = validated(component("unanswered", ["P1"]))

    assert result is not None and result[0].passage_labels == []


def test_duplicate_references_are_collapsed_in_order() -> None:
    result = validated(component("answered", ["P2", "P1", "P2"]))

    assert result is not None and result[0].passage_labels == ["P2", "P1"]


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["answered"], "answered"),
        (["answered", "answered"], "answered"),
        (["answered", "unanswered"], "partially_answered"),
        (["partially_answered"], "partially_answered"),
        (["unanswered", "partially_answered"], "partially_answered"),
        (["unanswered"], "unanswered"),
        (["unanswered", "unanswered"], "unanswered"),
        ([], "unanswered"),
    ],
)
def test_answer_coverage_is_computed_from_component_statuses(
    statuses: list[AnswerStatus], expected: AnswerStatus
) -> None:
    assert compute_coverage(statuses) == expected
