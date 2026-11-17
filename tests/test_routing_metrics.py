"""Summary metrics count mixed routes and failures without model calls."""

import pytest

from smartdesk.evaluation.routing_metrics import (
    SUMMARY_CHART_METRICS,
    publish_summary,
    routing_summary,
)


def test_mixed_routes_failures_and_percentiles():
    rows = [
        dict(
            group="mixed",
            expected_intent="kb",
            expected_domain="mixed",
            actual_intent="kb",
            actual_domain="it",
            latency_seconds=1,
        ),
        dict(
            group="hr",
            expected_intent="kb",
            expected_domain="hr",
            actual_intent="kb",
            actual_domain="hr",
            latency_seconds=3,
        ),
        dict(
            group="it",
            expected_intent="kb",
            expected_domain="it",
            error="Timeout",
            latency_seconds=5,
        ),
    ]
    result = routing_summary(rows)
    assert result["routing_exact_match_accuracy"] == pytest.approx(1 / 3)
    assert result["routing_error_rate"] == pytest.approx(1 / 3)
    assert result["routing_it_precision"] == 1
    assert result["routing_it_recall"] == 0.5
    assert result["routing_it_f1"] == pytest.approx(2 / 3)
    assert result["routing_hr_recall"] == 0.5
    assert result["routing_category_mixed_accuracy"] == 0
    assert result["routing_latency_p50_seconds"] == 3
    assert result["routing_latency_p95_seconds"] == 5


def test_summary_feedback_uses_experiment_and_stable_ids():
    from types import SimpleNamespace

    rows = [
        dict(
            group="small_talk",
            expected_intent="small_talk",
            expected_domain="none",
            actual_intent="small_talk",
            actual_domain="none",
            latency_seconds=2,
        )
    ]
    scores = routing_summary(rows)
    assert "routing_it_f1" not in scores
    calls = []
    client = SimpleNamespace(create_feedback=lambda *a, **kw: calls.append((a, kw)))
    project = SimpleNamespace(id="project")
    report = dict(results=rows, total=1)
    publish_summary(client, project, report)
    first = calls.copy()
    calls.clear()
    publish_summary(client, project, report)
    assert first == calls
    assert {args[1] for args, _ in calls} == {"routing_exact_match_accuracy"}
    assert all(kw["project_id"] == "project" and args[0] is None for args, kw in calls)


def test_follow_up_category_metrics_are_not_published():
    rows = [
        dict(
            group="follow_up",
            expected_intent="kb",
            expected_domain="it",
            actual_intent="kb",
            actual_domain="it",
            latency_seconds=1,
        )
    ]
    scores = routing_summary(rows)
    assert "routing_category_follow_up_accuracy" not in scores
    assert "routing_category_follow_up_cases" not in scores
    assert scores["routing_exact_match_accuracy"] == 1


def test_only_five_agreed_metrics_are_published():
    from types import SimpleNamespace

    rows = [
        dict(
            group=team,
            expected_intent="kb",
            expected_domain=team,
            actual_intent="kb",
            actual_domain=team,
            latency_seconds=1,
        )
        for team in ("it", "hr")
    ]
    calls = []
    client = SimpleNamespace(create_feedback=lambda *a, **kw: calls.append(a[1]))
    publish_summary(client, SimpleNamespace(id="project"), dict(results=rows, total=2))
    assert set(calls) == SUMMARY_CHART_METRICS
    assert len(calls) == 5
    assert "routing_error_rate" in routing_summary(rows)
    assert "routing_category_hr_cases" in routing_summary(rows)


def test_ui_breakdowns_include_followups_and_count_mixed_for_both_agents():
    from smartdesk.evaluation.routing_metrics import routing_breakdowns

    rows = [
        dict(
            group="mixed",
            expected_intent="kb",
            expected_domain="mixed",
            actual_intent="kb",
            actual_domain="it",
            latency_seconds=1,
        ),
        dict(
            group="follow_up",
            expected_intent="kb",
            expected_domain="hr",
            actual_intent="kb",
            actual_domain="hr",
            latency_seconds=1,
        ),
        dict(
            group="follow_up",
            expected_intent="kb",
            expected_domain="hr",
            error="Timeout",
            latency_seconds=1,
        ),
    ]
    agents, categories = routing_breakdowns(rows)
    assert agents[0] == {
        "Agent": "IT",
        "Precision": "100.0%",
        "Recall": "100.0%",
        "F1": "100.0%",
        "Cases": 1,
    }
    assert agents[1]["Cases"] == 3
    assert agents[1]["Recall"] == "33.3%"
    assert categories == [
        {"Category": "Follow up", "Accuracy": "50.0%", "Cases": 2},
        {"Category": "IT + HR", "Accuracy": "0.0%", "Cases": 1},
    ]
    assert routing_breakdowns([]) == ([], [])
