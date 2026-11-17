"""Prepare or publish a saved synthetic routing report without rerunning a model."""

import argparse
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langsmith import Client, tracing_context

from smartdesk.config import load_settings
from smartdesk.evaluation.guard import require_approved, text_sha256
from smartdesk.evaluation.publish import Bundle, assert_synthetic, bundle_counts, publish_bundle
from smartdesk.evaluation.routing_metrics import publish_summary
from smartdesk.evaluation.routing_run import DATASET, ROOT, load_cases


def build_routing_bundle(report: dict[str, Any]) -> Bundle:
    require_approved(DATASET, "evaluate")
    digest = text_sha256(DATASET)
    if report["dataset"] != DATASET.name or report["dataset_sha256"] != digest:
        raise ValueError("Report does not match the approved routing dataset")
    run_id = uuid.UUID(report["id"]).hex
    previous_name = f"smartdesk-eval-routing-{run_id}"
    name = f"Routing-{run_id[:8]}"
    identity_name = f"smartdesk-eval-synthetic-routing-v1-{digest[:8]}"
    dataset_name = "smartdesk-eval-routing-checks"
    cases = {c.id: c for c in load_cases()}
    examples, runs = [], []
    seen = set()
    for row in report["results"]:
        case = cases[row["id"]]
        if case.id in seen or (row["question"], row["expected_intent"], row["expected_domain"]) != (
            case.query,
            case.expected_intent,
            case.expected_domain,
        ):
            raise ValueError("Report case differs from its reference labels")
        seen.add(case.id)
        example_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{identity_name}/{case.id}"))
        trace_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{previous_name}/{case.id}"))
        inputs = {"question": case.query, "history": case.history}
        expected = {"intent": case.expected_intent, "domain": case.expected_domain}
        examples.append(
            {
                "id": example_id,
                "inputs": inputs,
                "outputs": expected,
                "metadata": {"case_id": case.id, "group": case.group},
            }
        )
        actual = {
            "intent": row.get("actual_intent"),
            "domain": row.get("actual_domain"),
            "error": row.get("error"),
        }
        feedback = []
        for key, correct in (
            (
                "routing_intent_accuracy",
                not actual["error"] and actual["intent"] == case.expected_intent,
            ),
            (
                "routing_domain_accuracy",
                not actual["error"] and actual["domain"] == case.expected_domain,
            ),
            (
                "routing_exact_route_match",
                not actual["error"]
                and actual["intent"] == case.expected_intent
                and actual["domain"] == case.expected_domain,
            ),
        ):
            feedback.append(
                {
                    "key": key,
                    "score": int(bool(correct)),
                    "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{trace_id}/{key}")),
                }
            )
        runs.append(
            {
                "id": trace_id,
                "example_id": example_id,
                "inputs": inputs,
                "outputs": actual,
                "latency_ms": row["latency_seconds"] * 1000,
                "metadata": {"case_id": case.id, "model": report["model"], "source_run_id": run_id},
                "feedback": feedback,
            }
        )
    if not runs:
        raise ValueError("No completed routing cases to publish")
    bundle = Bundle(
        dataset_name,
        {
            "synthetic": True,
            "scope": "classifier routing only",
            "previous_dataset_name": identity_name,
        },
        examples,
        [{"name": name, "previous_name": previous_name, "runs": runs}],
        {
            "source_run_id": run_id,
            "dataset_sha256": digest,
            "classifier_sha256": report["classifier_sha256"],
            "recorded_at_utc": report["created"],
            "configured_model": report["model"],
            "completed_cases": len(runs),
            "requested_cases": report["total"],
            "scope": "Saved classifier predictions; no model calls repeated",
        },
    )
    assert_synthetic(bundle)
    return bundle


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--repair-metadata", action="store_true")
    args = parser.parse_args()
    report = json.loads(args.results.read_text(encoding="utf-8"))
    bundle = build_routing_bundle(report)
    folder = ROOT / "eval-runs" / f"publish-routing-{report['id']}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "bundle.json").write_text(json.dumps(bundle.as_dict(), indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "prepared": bundle_counts(bundle),
                "dataset": bundle.dataset_name,
                "experiment": bundle.experiments[0]["name"],
            }
        )
    )
    if not args.upload and not args.verify_only and not args.repair_metadata:
        return
    require_approved(DATASET, "publish")
    settings = load_settings(check_provider=False)
    if settings.langsmith_api_key is None:
        raise ValueError("LangSmith API key is not configured")
    client = Client(
        api_key=settings.langsmith_api_key.get_secret_value(), api_url=settings.langsmith_endpoint
    )
    with tracing_context(enabled=False):
        counts = (
            publish_bundle(bundle, client, application_project=settings.langsmith_project)
            if args.upload
            else {"upload_repeated": False}
        )
        client.flush()
        dataset = client.read_dataset(dataset_name=bundle.dataset_name)
        project = client.read_project(project_name=bundle.experiments[0]["name"])
        examples = list(client.list_examples(dataset_id=dataset.id))
        runs = list(client.list_runs(project_name=bundle.experiments[0]["name"]))
        feedback = list(client.list_feedback(run_ids=[run.id for run in runs])) if runs else []
        if args.upload or args.repair_metadata:
            version = max(e.modified_at or e.created_at for e in examples).isoformat()
            project = client.update_project(
                project.id,
                metadata={
                    **project.metadata,
                    "dataset_version": version,
                    "dataset_splits": ["base"],
                },
                end_time=max((r.end_time for r in runs if r.end_time), default=datetime.now(UTC)),
            )
        if args.upload:
            publish_summary(client, project, report)
        version = project.metadata.get("dataset_version")
        version_examples = (
            list(client.list_examples(dataset_id=dataset.id, as_of=version)) if version else []
        )
        if len(runs) != len(bundle.examples):
            raise RuntimeError(
                f"Read-back found {len(runs)} runs; expected {len(bundle.examples)}."
            )
        receipt = {
            "counts": counts,
            "verified_examples_in_dataset": len(examples),
            "verified_runs": len(runs),
            "verified_feedback": len(feedback),
            "verified_examples_at_experiment_version": len(version_examples),
            "dataset_url": dataset.url,
            "experiment_url": project.url,
        }
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
