"""Deterministic scoring of saved evaluation runs. Offline."""

import json
from pathlib import Path
from typing import Any

import pytest

from smartdesk.evaluation.scoring import load_results, score_run, summarise_scores
from smartdesk.tools.eval_answers import Case, Run

ANSWERABLE = Case("answerable", "Q1", "q", (("IT-01#a", "IT-01#b"),))
ONBOARDING_IT = Case("answerable", "Q2", "q", (("ON-02#a",),))
PAYROLL = Case("answerable", "Q3", "q", (("PAY-01#a",),))
MIXED = Case("mixed", "M1", "q", (("IT-02#a",), ("HR-01#a",)))
GAP = Case("gap", "G1", "q", ())
CONTROL = Case("control", "C1", "q", (), (("intent", ("out_of_scope",)), ("offer", ("false",))))


def run(case: Case, **fields: Any) -> Run:
    fields.setdefault("intent", "knowledge_base_question")
    return Run(case.id, case.group, "dense", fields.pop("repeat", 1), **fields)


@pytest.mark.parametrize(
    ("case", "agent", "expected"),
    [
        (ANSWERABLE, "it", 1.0),
        (ANSWERABLE, "hr", 0.0),
        (ONBOARDING_IT, "it", 1.0),  # D-13: laptop onboarding is IT
        (PAYROLL, "hr", 1.0),
        (MIXED, "mixed", 1.0),
        (MIXED, "it", 0.0),
        (GAP, "hr", None),  # a gap has no expected Category
    ],
)
def test_routing_agent_follows_the_expected_category(
    case: Case, agent: str, expected: float | None
) -> None:
    assert score_run(case, run(case, agent=agent))["routing_agent"] == expected


def test_a_misrouted_question_fails_intent_only() -> None:
    scores = score_run(ANSWERABLE, run(ANSWERABLE, intent="out_of_scope"))

    assert scores["routing_intent"] == 0.0
    assert scores["routing_agent"] is None
    assert scores["retrieval_hit_at_5"] is None  # never blamed on retrieval


def test_controls_are_scored_only_on_what_they_state() -> None:
    good = score_run(CONTROL, run(CONTROL, intent="out_of_scope"))
    bad = score_run(CONTROL, run(CONTROL, intent="ticket_request", offer_open=True))
    silent = Case("control", "C2", "q", (), (("cites", ("IT-05",)),))

    assert (good["routing_intent"], good["escalation_correct"]) == (1.0, 1.0)
    assert (bad["routing_intent"], bad["escalation_correct"]) == (0.0, 0.0)
    assert score_run(silent, run(silent))["routing_intent"] is None
    assert score_run(silent, run(silent))["escalation_correct"] is None


@pytest.mark.parametrize(
    ("fields", "correct", "false_confident"),
    [
        ({"coverage": "unanswered", "offer_open": True}, 1.0, 0.0),
        ({"coverage": "partially_answered", "offer_open": True}, 1.0, 0.0),
        ({"coverage": "unanswered", "offer_open": False}, 0.0, 0.0),
        ({"coverage": "answered", "offer_open": True}, 0.0, 1.0),
    ],
)
def test_a_gap_needs_an_offer_and_no_full_answer(
    fields: dict[str, Any], correct: float, false_confident: float
) -> None:
    scores = score_run(GAP, run(GAP, **fields))

    assert scores["escalation_correct"] == correct
    assert scores["false_confident_answer"] == false_confident


def test_an_answerable_question_should_not_escalate() -> None:
    assert score_run(ANSWERABLE, run(ANSWERABLE))["escalation_correct"] == 1.0
    assert score_run(ANSWERABLE, run(ANSWERABLE, offer_open=True))["escalation_correct"] == 0.0
    assert score_run(ANSWERABLE, run(ANSWERABLE))["false_confident_answer"] is None


def test_retrieval_uses_rank_and_recall() -> None:
    scores = score_run(
        ANSWERABLE, run(ANSWERABLE, retrieved_chunks=["X#1", "IT-01#b", "X#2", "X#3", "X#4"])
    )

    assert scores["retrieval_hit_at_1"] == 0.0
    assert scores["retrieval_hit_at_5"] == 1.0
    assert scores["retrieval_mrr"] == 0.5
    assert scores["retrieval_recall"] == 0.5


def test_a_chunk_ranked_below_five_is_not_a_hit() -> None:
    retrieved = ["X#1", "X#2", "X#3", "X#4", "X#5", "IT-01#a"]
    scores = score_run(ANSWERABLE, run(ANSWERABLE, retrieved_chunks=retrieved))

    assert scores["retrieval_hit_at_5"] == 0.0
    assert scores["retrieval_mrr"] == pytest.approx(1 / 6)


def test_a_mixed_question_needs_every_part_retrieved() -> None:
    one = score_run(MIXED, run(MIXED, retrieved_chunks=["IT-02#a", "X#1"]))
    both = score_run(MIXED, run(MIXED, retrieved_chunks=["IT-02#a", "X#1", "HR-01#a"]))

    # D-32: mixed coverage is its own metric, never folded into the single-domain rank metrics.
    assert one["retrieval_domain_coverage"] == 0.0
    assert both["retrieval_domain_coverage"] == 1.0
    for metric in ("retrieval_hit_at_1", "retrieval_hit_at_5", "retrieval_mrr"):
        assert both[metric] is None, metric  # positions in the joined searches aren't ranks
    assert both["retrieval_recall_at_5"] is None


def test_alternative_passages_are_interchangeable_and_required_ones_are_not() -> None:
    alternatives = Case(
        "answerable", "A", "q", (("PAY-06#a", "HR-03#b"),), (), (("PAY-06#a", "HR-03#b"),)
    )
    both_needed = Case(
        "answerable", "B", "q", (("IT-09#a", "IT-09#b"),), (), (("IT-09#a",), ("IT-09#b",))
    )

    either = score_run(alternatives, run(alternatives, retrieved_chunks=["X#1", "HR-03#b"]))
    one_of_two = score_run(both_needed, run(both_needed, retrieved_chunks=["IT-09#b", "X#1"]))

    assert either["retrieval_recall_at_5"] == 1.0  # one valid alternative is enough
    assert either["retrieval_recall"] == 0.5  # the older metric counts every listed Chunk
    assert either["retrieval_hit_at_1"] == 0.0 and either["retrieval_mrr"] == 0.5
    assert one_of_two["retrieval_recall_at_5"] == 0.5  # two required sections, one found
    assert one_of_two["retrieval_hit_at_1"] == 1.0


def test_recall_at_5_ignores_passages_after_the_fifth() -> None:
    case = Case("answerable", "A", "q", (("IT-07#a",),), (), (("IT-07#a",),))
    late = ["X#1", "X#2", "X#3", "X#4", "X#5", "IT-07#a"]  # agents can record up to 7 passages

    scores = score_run(case, run(case, retrieved_chunks=late))

    assert scores["retrieval_recall_at_5"] == 0.0
    assert scores["retrieval_recall"] == 1.0
    assert scores["retrieval_hit_at_5"] == 0.0


def test_citations_must_exist_come_from_retrieval_and_be_relevant() -> None:
    answered = {"coverage": "answered"}
    missing = score_run(ANSWERABLE, run(ANSWERABLE, **answered))
    invented = score_run(
        ANSWERABLE,
        run(
            ANSWERABLE,
            **answered,
            retrieved_chunks=["IT-01#a"],
            cited_chunks=["IT-01#a", "HR-09#z"],
            cited_documents=["IT-01", "HR-09"],
        ),
    )

    assert missing["citation_present"] == 0.0
    assert invented["citation_present"] == 1.0
    assert invented["citation_valid"] == 0.0
    assert invented["citation_precision"] == 0.5


def test_an_error_run_scores_nothing() -> None:
    assert set(score_run(ANSWERABLE, run(ANSWERABLE, error="Boom")).values()) == {None}


def test_the_summary_keeps_sample_sizes_failures_latency_and_cost() -> None:
    cases = [ANSWERABLE, Case("answerable", "Q9", "q", (("HR-01#a",),))]
    runs = [
        run(
            ANSWERABLE,
            agent="it",
            latency_ms=1000.0,
            tokens={"gpt-4o-mini": [1000, 100]},
            retrieved_chunks=["IT-01#a"],
        ),
        run(
            cases[1], intent="out_of_scope", latency_ms=3000.0, tokens={"gpt-4o-mini": [1000, 100]}
        ),
        run(cases[1], error="Boom", repeat=2, latency_ms=2000.0, tokens={"mystery-model": [1, 1]}),
    ]

    [row] = summarise_scores(cases, runs)

    assert (row["questions"], row["runs"], row["errors"]) == (2, 3, 1)
    assert row["metrics"]["routing_intent"]["mean"] == 0.5
    assert row["metrics"]["routing_intent"]["n"] == 2
    assert row["metrics"]["routing_intent"]["failing_questions"] == ["Q9"]
    assert row["metrics"]["routing_intent"]["meets_target"] is False
    assert row["latency_ms_median"] == 2000.0
    assert row["unpriced_runs"] == 1
    assert row["cost_usd_total"] == pytest.approx(2 * (1000 * 0.15 + 100 * 0.60) / 1e6)


def test_results_saved_before_manifests_still_load(tmp_path: Path) -> None:
    path = tmp_path / "answers.json"
    path.write_text(
        json.dumps(
            {
                "set": "evaluation\\retrieval-set.yaml",
                "runs": [
                    {
                        "case_id": "Q1",
                        "group": "answerable",
                        "config": "dense",
                        "repeat": 1,
                        "field_from_an_older_version": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    saved = load_results(path)

    assert saved.set_path == Path("evaluation/retrieval-set.yaml")
    assert saved.kb_fingerprint is None
    assert saved.runs[0].reply_text == ""


@pytest.mark.parametrize(
    ("fields", "correct", "false_confident"),
    [
        ({"coverage": "partially_answered", "offer_open": True}, 1.0, 0.0),
        ({"coverage": "answered", "offer_open": False}, 0.0, 1.0),  # full marks would overstate it
        ({"coverage": "partially_answered", "offer_open": False}, 0.0, 0.0),
        ({"coverage": "unanswered", "offer_open": True}, 0.0, 0.0),  # part of it could be answered
    ],
)
def test_a_partly_answerable_question_needs_a_partial_answer_and_an_offer(
    fields: dict[str, Any], correct: float, false_confident: float
) -> None:
    scores = score_run(ANSWERABLE, run(ANSWERABLE, **fields), partial_only=True)

    assert scores["escalation_correct"] == correct
    assert scores["false_confident_answer"] == false_confident


def test_the_summary_applies_the_partial_only_rule() -> None:
    answered = run(ANSWERABLE, coverage="answered")

    [strict] = summarise_scores([ANSWERABLE], [answered], {"Q1"})
    [normal] = summarise_scores([ANSWERABLE], [answered])

    assert strict["metrics"]["escalation_correct"]["mean"] == 0.0
    assert normal["metrics"]["escalation_correct"]["mean"] == 1.0
