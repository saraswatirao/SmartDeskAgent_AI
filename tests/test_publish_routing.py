"""Offline checks for publishing saved classifier predictions."""

from copy import deepcopy

import pytest

from smartdesk.evaluation.guard import text_sha256
from smartdesk.evaluation.publish import bundle_counts
from smartdesk.evaluation.routing_run import DATASET, load_cases
from smartdesk.tools.publish_routing import build_routing_bundle


def report():
    cases = load_cases()[:2]
    return {
        "id": "5fe5e6a0fcd149d99662b9d00d5e1e43",
        "created": "2026-11-12 12:00:00",
        "dataset": DATASET.name,
        "dataset_sha256": text_sha256(DATASET),
        "classifier_sha256": "recorded-hash",
        "model": "test",
        "total": 2,
        "results": [
            {
                "id": c.id,
                "question": c.query,
                "expected_intent": c.expected_intent,
                "expected_domain": c.expected_domain,
                "actual_intent": c.expected_intent,
                "actual_domain": c.expected_domain,
                "latency_seconds": 1.0,
                "intent_correct": False,
            }
            for c in cases
        ],
    }


def test_stable_ids_and_scores_are_recomputed_without_models():
    data = report()
    first = build_routing_bundle(data)
    assert first == build_routing_bundle(deepcopy(data))
    assert bundle_counts(first) == {"examples": 2, "experiments": 1, "runs": 2, "feedback": 6}
    assert all(f["score"] == 1 for r in first.experiments[0]["runs"] for f in r["feedback"])
    assert first.experiments[0]["name"] == "Routing-5fe5e6a0"
    assert first.experiments[0]["previous_name"] == "smartdesk-eval-routing-" + data["id"]


def test_changed_reference_data_is_refused():
    data = report()
    data["results"][0]["question"] = "Something else"
    with pytest.raises(ValueError):
        build_routing_bundle(data)
    data = report()
    data["dataset_sha256"] = "changed"
    with pytest.raises(ValueError):
        build_routing_bundle(data)
