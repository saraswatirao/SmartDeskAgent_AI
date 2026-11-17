"""Deterministic routing metrics from reference labels and saved predictions."""

import math
import uuid

SUMMARY_CHART_METRICS = frozenset(
    {
        "routing_exact_match_accuracy",
        "routing_hr_precision",
        "routing_hr_recall",
        "routing_hr_f1",
        "routing_it_f1",
    }
)


def routing_summary(rows):
    def exact(row):
        return (
            not row.get("error")
            and row.get("actual_intent") == row["expected_intent"]
            and row.get("actual_domain") == row["expected_domain"]
        )

    scores = {
        "routing_exact_match_accuracy": sum(bool(exact(r)) for r in rows) / len(rows),
        "routing_error_rate": sum(bool(r.get("error")) for r in rows) / len(rows),
        "routing_completed_cases": len(rows),
    }
    for team in ("it", "hr"):
        expected = [r["expected_domain"] in {team, "mixed"} for r in rows]
        predicted = [not r.get("error") and r.get("actual_domain") in {team, "mixed"} for r in rows]
        tp = sum(e and p for e, p in zip(expected, predicted, strict=True))
        support, selected = sum(expected), sum(predicted)
        scores[f"routing_{team}_support"] = support
        if selected:
            scores[f"routing_{team}_precision"] = tp / selected
        if support:
            scores[f"routing_{team}_recall"] = tp / support
        if support + selected:
            scores[f"routing_{team}_f1"] = 2 * tp / (support + selected)
    for group in sorted({r["group"] for r in rows} - {"follow_up"}):
        subset = [r for r in rows if r["group"] == group]
        scores[f"routing_category_{group}_accuracy"] = sum(bool(exact(r)) for r in subset) / len(
            subset
        )
        scores[f"routing_category_{group}_cases"] = len(subset)
    latencies = sorted(r["latency_seconds"] for r in rows)
    middle = len(latencies) // 2
    scores["routing_latency_p50_seconds"] = (
        latencies[middle] if len(latencies) % 2 else sum(latencies[middle - 1 : middle + 1]) / 2
    )
    scores["routing_latency_p95_seconds"] = latencies[math.ceil(0.95 * len(latencies)) - 1]
    return scores


def publish_summary(client, project, report):
    for key, score in routing_summary(report["results"]).items():
        if key not in SUMMARY_CHART_METRICS:
            continue
        client.create_feedback(
            None,
            key,
            score=score,
            project_id=project.id,
            feedback_id=str(
                uuid.uuid5(uuid.NAMESPACE_URL, f"{project.id}/routing-summary-v1/{key}")
            ),
            comment="Routing selection only. Saved cases; errors count as incorrect. "
            "Undefined precision/recall omitted. P95 uses nearest rank. "
            f"{len(report['results'])}/{report['total']} cases recorded.",
        )


def routing_breakdowns(rows):
    """UI breakdowns include every recorded category, independent of chart visibility."""
    if not rows:
        return [], []
    scores = routing_summary(rows)

    def percent(value):
        return "N/A" if value is None else f"{value:.1%}"

    agents = [
        {
            "Agent": team.upper(),
            "Precision": percent(scores.get(f"routing_{team}_precision")),
            "Recall": percent(scores.get(f"routing_{team}_recall")),
            "F1": percent(scores.get(f"routing_{team}_f1")),
            "Cases": scores[f"routing_{team}_support"],
        }
        for team in ("it", "hr")
    ]
    names = {"it": "IT", "hr": "HR", "mixed": "IT + HR"}
    categories = []
    for group in sorted({r["group"] for r in rows}):
        subset = [r for r in rows if r["group"] == group]
        correct = sum(
            not r.get("error")
            and r.get("actual_intent") == r["expected_intent"]
            and r.get("actual_domain") == r["expected_domain"]
            for r in subset
        )
        categories.append(
            {
                "Category": names.get(group, group.replace("_", " ").capitalize()),
                "Accuracy": percent(correct / len(subset)),
                "Cases": len(subset),
            }
        )
    return agents, categories
