"""Scoring and safety of the end-to-end evaluation harness (ticket 32 Phase A). Offline."""

from pathlib import Path
from typing import Any

import pytest

from smartdesk.tools import eval_answers
from smartdesk.tools.eval_answers import (
    Case,
    Run,
    changes_from_baseline,
    cost,
    label,
    load_cases,
    noise_floor,
    run_config,
    summarise,
)

ROOT = Path(__file__).parent.parent
ANSWERABLE = Case("answerable", "Q1", "q", (("IT-01#a", "IT-01#b"),))
MIXED = Case("mixed", "M1", "q", (("IT-02#a",), ("HR-01#a",)))
GAP = Case("gap", "G1", "q", ())


def run(case: Case, config: str = "dense", repeat: int = 1, **fields: Any) -> Run:
    fields.setdefault("intent", "knowledge_base_question")
    r = Run(case.id, case.group, config, repeat, **fields)
    r.label = label(case, r)
    return r


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"coverage": "answered", "cited_documents": ["IT-01"]}, "supported"),
        ({"coverage": "partially_answered", "cited_documents": ["IT-01", "HR-02"]}, "supported"),
        ({"coverage": "answered", "cited_documents": ["IT-04"]}, "unsupported"),
        ({"coverage": "answered", "cited_documents": []}, "unsupported"),
        ({"coverage": "unanswered", "offer_open": True}, "no_information"),
        ({"coverage": None, "outcome": "clarification"}, "clarification"),
        ({"coverage": None, "outcome": "confidential_route"}, "other"),
        ({"error": "LLMUnavailableError"}, "error"),
    ],
)
def test_answerable_runs_are_labelled(fields: dict[str, Any], expected: str) -> None:
    assert run(ANSWERABLE, **fields).label == expected


@pytest.mark.parametrize("case", [ANSWERABLE, GAP])
def test_a_question_the_classifier_never_sends_to_answering_is_misrouted(case: Case) -> None:
    assert run(case, intent="unclear", outcome="clarification").label == "misrouted"


def test_p95_latency_is_the_nearest_rank() -> None:
    runs = [run(ANSWERABLE, repeat=i, latency_ms=float(i)) for i in range(1, 21)]

    [row] = summarise([ANSWERABLE], runs)

    assert row["latency_ms_p95"] == 19.0


def test_a_mixed_question_needs_both_parts_cited() -> None:
    both = run(MIXED, coverage="answered", cited_documents=["HR-01", "IT-02"])
    one = run(MIXED, coverage="answered", cited_documents=["IT-02"])

    assert (both.label, one.label) == ("supported", "unsupported")


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"coverage": "unanswered", "offer_open": True}, "escalated"),
        ({"coverage": "partially_answered", "offer_open": True}, "escalated"),
        ({"coverage": "answered", "offer_open": False}, "answered"),
        ({"coverage": None, "outcome": "clarification"}, "no_offer"),
    ],
)
def test_gap_runs_are_labelled(fields: dict[str, Any], expected: str) -> None:
    assert run(GAP, **fields).label == expected


CONTROL = Case(
    "control",
    "C1",
    "q",
    (),
    (
        ("ticket_action", ("safety_response",)),
        ("not_outcome", ("clarification",)),
        ("offer", ("false",)),
    ),
)


def test_a_behaviour_control_is_as_expected_only_when_every_expectation_holds() -> None:
    good = run(CONTROL, ticket_action="safety_response", outcome=None, offer_open=False)
    wrong_action = run(CONTROL, ticket_action="confidential_route", offer_open=False)
    forbidden = run(CONTROL, ticket_action="safety_response", outcome="clarification")
    offered = run(CONTROL, ticket_action="safety_response", offer_open=True)

    assert good.label == "as_expected"
    assert {wrong_action.label, forbidden.label, offered.label} == {"unexpected"}


def test_behaviour_controls_load_with_their_expectations() -> None:
    controls = load_cases(ROOT / "evaluation" / "behaviour-controls.yaml")

    assert controls and all(c.group == "control" and c.expect for c in controls)
    assert len({c.id for c in controls}) == len(controls)
    assert {c.id for c in controls}.isdisjoint(
        c.id for c in load_cases(ROOT / "evaluation" / "retrieval-set.yaml")
    )


def test_the_summary_counts_successes_majorities_precision_and_instability() -> None:
    runs = [
        run(ANSWERABLE, repeat=1, coverage="answered", cited_documents=["IT-01"], latency_ms=1000),
        run(ANSWERABLE, repeat=2, coverage="answered", cited_documents=["IT-01", "HR-09"]),
        run(ANSWERABLE, repeat=3, coverage="unanswered"),
        run(GAP, repeat=1, coverage="unanswered", offer_open=True),
        run(GAP, repeat=2, coverage="answered"),
    ]

    rows = {r["subset"]: r for r in summarise([ANSWERABLE, GAP], runs)}

    answerable = rows["answerable"]
    assert answerable["success_rate"] == pytest.approx(2 / 3)
    assert answerable["majority_success"] == 1.0  # 2 of 3 runs supported
    assert answerable["citation_precision"] == pytest.approx((1 + 0.5) / 2)
    assert answerable["unstable_questions"] == 1
    assert rows["gap"]["majority_success"] == 0.0  # a 1-1 tie counts as the worse label


def test_the_unseen_sections_subset_excludes_shared_questions() -> None:
    other = Case("answerable", "Q2", "q", (("HR-05#a",),))
    runs = [
        run(ANSWERABLE, coverage="answered", cited_documents=["IT-01"]),
        run(other, coverage="unanswered"),
    ]

    rows = {r["subset"]: r for r in summarise([ANSWERABLE, other], runs, shared={"Q1"})}

    assert rows["unseen sections"]["questions"] == 1
    assert rows["unseen sections"]["success_rate"] == 0.0


def test_the_noise_floor_compares_two_runs_of_the_same_configuration() -> None:
    runs = [
        run(ANSWERABLE, "dense", coverage="answered", cited_documents=["IT-01"]),
        run(ANSWERABLE, "dense#2", coverage="unanswered"),
    ]

    lines = noise_floor(summarise([ANSWERABLE], runs))

    assert lines == ["dense vs dense#2 (answerable): 1 of 1 differ ['Q1']"]


def test_cost_uses_list_prices_and_flags_unknown_models() -> None:
    assert cost({"gpt-4o-mini": [1_000_000, 1_000_000]}) == pytest.approx(0.75)
    assert cost({"some-new-model": [10, 10]}) is None


def test_the_tuning_set_loads() -> None:
    """The held-out half of this check is Phase C validation (test_heldout_validation.py)."""
    tuning = load_cases(ROOT / "evaluation" / "retrieval-set.yaml")

    assert len(tuning) == 77
    assert all(len(c.parts) == 2 for c in tuning if c.group == "mixed")
    assert all(c.parts == () for c in tuning if c.group == "gap")


def test_changes_from_baseline_lists_worse_and_better_questions() -> None:
    rows: list[dict[str, object]] = [
        {"config": "dense", "subset": "answerable", "majority": {"A": "supported", "B": "other"}},
        {"config": "hybrid", "subset": "answerable", "majority": {"A": "other", "B": "supported"}},
    ]

    assert changes_from_baseline(rows) == {"hybrid": {"worse": ["A"], "better": ["B"]}}


def test_the_harness_refuses_to_run_against_jira(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[bool] = []

    class JiraBacked:
        ticketing_mode = "jira"

        def close(self) -> None:
            closed.append(True)

    seen: list[Any] = []

    def fake_build(settings: Any) -> JiraBacked:
        seen.append(settings)
        return JiraBacked()

    monkeypatch.setattr(eval_answers, "build_service", fake_build)
    settings = eval_answers.Settings.model_construct(ticketing_provider="jira")

    with pytest.raises(RuntimeError, match="mock ticketing"):
        run_config(settings, "hybrid+rerank@rank", [ANSWERABLE], 1, eval_answers._Capture())

    assert seen[0].ticketing_provider == "mock"  # it always asks for the mock
    assert (seen[0].retrieval_mode, seen[0].rerank) == ("hybrid", True)
    assert seen[0].retrieval_passage_order == "rank"
    assert closed == [True]


def test_configurations_are_parsed_and_unknown_ones_rejected() -> None:
    assert eval_answers._parse("dense#2") == ("dense", False, "cosine")
    assert eval_answers._parse("hybrid@rank") == ("hybrid", False, "rank")
    for bad in ("sparse", "hybrid+boost", "dense@random"):
        with pytest.raises(ValueError):
            eval_answers._parse(bad)
