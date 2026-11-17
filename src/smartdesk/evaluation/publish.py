"""Turning a saved evaluation run into a LangSmith dataset and experiment (D-22).

`build_bundle` is offline and writes nothing outside the caller's folder. `publish_bundle` uploads,
and is only called by `smartdesk.tools.eval_publish` after explicit confirmation.

**Separate from real traces.** Application traces carry only allow-listed, redacted fields
(`observability.tracing`). This module never touches that tracer. It uses its own client and names:
datasets and experiments start with `smartdesk-eval`, and a project with the application's trace
project name is refused. Bundles hold synthetic questions and answers about fictional NovaTech;
`assert_synthetic` refuses one that contains a real-looking email address or a credential.
"""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from smartdesk.evaluation.guard import require_approved, text_sha256
from smartdesk.evaluation.judges import JUDGE_CALIBRATION, Reference
from smartdesk.evaluation.scoring import RATE_METRICS, SavedResults, score_run
from smartdesk.tools.eval_answers import Case, Run, cost

PREFIX = "smartdesk-eval"
_NAMESPACE = uuid.UUID("6f0f3f7e-5a55-4d2b-9a55-0c1f3f0e9a11")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
_CREDENTIAL = re.compile(r"\b(?:lsv2_|sk-[A-Za-z0-9]|ATATT|ghp_)[\w-]{6,}")


class NotSyntheticError(Exception):
    """A bundle holds something that isn't fictional evaluation data; nothing may be uploaded."""


def _identity(*parts: object) -> str:
    return str(uuid.uuid5(_NAMESPACE, "\0".join(str(p) for p in parts)))


@dataclass(frozen=True)
class Bundle:
    """Everything one upload would send. Stable IDs make a repeated upload update, not duplicate."""

    dataset_name: str
    dataset_metadata: dict[str, Any]
    examples: list[dict[str, Any]]
    experiments: list[dict[str, Any]]
    provenance: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset_name": self.dataset_name,
            "dataset_metadata": self.dataset_metadata,
            "examples": self.examples,
            "experiments": self.experiments,
            "provenance": self.provenance,
        }


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [s for item in value.values() for s in _strings(item)]
    if isinstance(value, Sequence):
        return [s for item in value for s in _strings(item)]
    return []


def assert_synthetic(bundle: Bundle) -> None:
    """Refuse a real-looking email address or a credential anywhere in the bundle."""
    for text in _strings(bundle.as_dict()):
        if _CREDENTIAL.search(text):
            raise NotSyntheticError("The bundle contains something that looks like a credential.")
        for domain in _EMAIL.findall(text):
            if not domain.lower().endswith(".example"):
                raise NotSyntheticError("The bundle contains a real-looking email address.")


def _experiment_name(label: str, config: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9-]+", "-", f"{label}-{config}").strip("-")
    return f"{PREFIX}-{safe}"


def _run_outputs(run: Run) -> dict[str, Any]:
    return {
        "intent": run.intent,
        "agent": run.agent,
        "coverage": run.coverage,
        "outcome": run.outcome,
        "offer_open": run.offer_open,
        "cited_chunks": run.cited_chunks,
        "retrieved_chunks": run.retrieved_chunks,
        "reply": run.reply_text or run.reply_start,
        "reply_truncated": not run.reply_text,
        "error": run.error,
    }


def _feedback(
    case: Case,
    run: Run,
    run_id: str,
    judge_scores: Mapping[tuple[str, str, str, int], float],
    *,
    partial_only: bool,
) -> list[dict[str, Any]]:
    scores = score_run(case, run, partial_only=partial_only)
    feedback = [
        {"key": metric, "score": scores[metric]}
        for metric in RATE_METRICS
        if scores[metric] is not None
    ]
    feedback.append({"key": "latency_seconds", "score": run.latency_ms / 1000})
    spent = cost(run.tokens)
    if spent is not None:
        feedback.append({"key": "cost_usd", "score": spent})
    for (judge, config, case_id, repeat), score in judge_scores.items():
        if (config, case_id, repeat) == (run.config, run.case_id, run.repeat):
            feedback.append({"key": f"judge_{judge}", "score": score, "comment": JUDGE_CALIBRATION})
    for item in feedback:
        item["id"] = _identity(run_id, item["key"])
    return feedback


def build_bundle(
    saved: SavedResults,
    cases: Sequence[Case],
    references: Mapping[str, Reference],
    *,
    label: str,
    current_kb_fingerprint: str,
    judge_scores: Mapping[tuple[str, str, str, int], float] | None = None,
    reference_version: str | None = None,
) -> Bundle:
    """The dataset and experiments for one saved run. No network. Only for an approved dataset
    (`guard.require_approved`); uploading needs the "publish" approval too, checked by the tool."""
    require_approved(saved.set_path, "evaluate")
    set_hash = text_sha256(saved.set_path)
    by_id = {c.id: c for c in cases}
    unknown = sorted({r.case_id for r in saved.runs} - set(by_id))
    if unknown:
        raise ValueError(f"{len(unknown)} saved runs have questions that aren't in the set.")

    dataset_name = f"{PREFIX}-synthetic-{saved.set_path.stem}-{set_hash[:8]}"
    examples = []
    for case in cases:
        reference = references.get(case.id)
        examples.append(
            {
                "id": _identity(dataset_name, case.id),
                "inputs": {"question": case.query},
                "outputs": {
                    "relevant_parts": [list(part) for part in case.parts],
                    # Only for sets that define them, so earlier bundles are unchanged (D-32).
                    **(
                        {"evidence_groups": [list(group) for group in case.evidence]}
                        if case.evidence
                        else {}
                    ),
                    "expected_behaviour": {k: list(v) for k, v in case.expect},
                    "reference_facts": list(reference.facts) if reference else [],
                    "must_not_assert": reference.must_not_assert if reference else None,
                    "reference_basis": reference.basis if reference else None,
                    "full_credit_requires": reference.full_credit_requires if reference else None,
                },
                "metadata": {"case_id": case.id, "group": case.group, "synthetic": True},
            }
        )

    experiments = []
    scored = judge_scores or {}
    partial_only = {c for c, r in references.items() if r.basis == "partial_only"}
    for config in dict.fromkeys(r.config for r in saved.runs):
        name = _experiment_name(label, config)
        runs = []
        for run in (r for r in saved.runs if r.config == config):
            run_id = _identity(name, run.case_id, run.repeat)
            runs.append(
                {
                    "id": run_id,
                    "example_id": _identity(dataset_name, run.case_id),
                    "inputs": {"question": by_id[run.case_id].query},
                    "outputs": _run_outputs(run),
                    "latency_ms": run.latency_ms,
                    "metadata": {"case_id": run.case_id, "group": run.group, "repeat": run.repeat},
                    "feedback": _feedback(
                        by_id[run.case_id],
                        run,
                        run_id,
                        scored,
                        partial_only=run.case_id in partial_only,
                    ),
                }
            )
        experiments.append({"name": name, "config": config, "runs": runs})

    provenance = {
        "source_file": saved.path.name,
        "set": saved.set_path.as_posix(),
        "set_sha256": set_hash,
        # None: saved before runs recorded the set's hash, so it can't be known.
        "labels_changed_since_run": None
        if saved.set_sha256 is None
        else saved.set_sha256 != set_hash,
        "run_kb_fingerprint": saved.kb_fingerprint,
        "current_kb_fingerprint": current_kb_fingerprint,
        "run_used_current_kb": (
            None if saved.kb_fingerprint is None else saved.kb_fingerprint == current_kb_fingerprint
        ),
        "reference_facts_version": reference_version,
        # Scores that weren't calculated are absent, never zero.
        "judge_scores": len(scored),
        "judge_status": JUDGE_CALIBRATION if scored else "not run",
        "complete": saved.complete,
        "full_replies": sum(1 for r in saved.runs if r.reply_text),
        "truncated_replies": sum(1 for r in saved.runs if not r.reply_text),
    }
    bundle = Bundle(
        dataset_name,
        {"synthetic": True, "source": "SmartDesk evaluation sets; fictional NovaTech"},
        examples,
        experiments,
        provenance,
    )
    assert_synthetic(bundle)
    return bundle


def publish_bundle(bundle: Bundle, client: Any, *, application_project: str) -> dict[str, int]:
    """Upload a bundle with a `langsmith.Client`. New examples only, and fixed run and feedback IDs,
    so repeating is safe."""
    assert_synthetic(bundle)
    if not bundle.dataset_name.startswith(PREFIX):
        raise ValueError(f"Evaluation datasets must start with {PREFIX}.")
    for experiment in bundle.experiments:
        name = experiment["name"]
        routing_id = bundle.provenance.get("source_run_id", "")
        routing_alias = (
            bundle.dataset_name == "smartdesk-eval-routing-checks"
            and len(routing_id) == 32
            and name == f"Routing-{routing_id[:8]}"
            and experiment.get("previous_name") == f"{PREFIX}-routing-{routing_id}"
        )
        answer_id = bundle.provenance.get("source_answer_run_id", "")
        answer_alias = (
            len(answer_id) == 32
            and all(char in "0123456789abcdef" for char in answer_id)
            and experiment.get("previous_name")
            == _experiment_name(f"answer-ui-{answer_id}", experiment.get("config", ""))
            and name == f"Answer Quality - {len(experiment['runs'])} questions - {answer_id[:8]}"
        )
        allowed_alias = routing_alias or answer_alias
        if experiment.get("previous_name") and not allowed_alias:
            raise ValueError("Only approved evaluation experiment aliases may be renamed.")
        if name == application_project or (not name.startswith(f"{PREFIX}-") and not allowed_alias):
            raise ValueError(f"{name} isn't a separate evaluation project.")

    previous_name = bundle.dataset_metadata.get("previous_dataset_name")
    if (
        previous_name
        and str(previous_name).startswith(f"{PREFIX}-")
        and not client.has_dataset(dataset_name=bundle.dataset_name)
        and client.has_dataset(dataset_name=previous_name)
    ):
        previous = client.read_dataset(dataset_name=previous_name)
        client.request_with_retries(
            "PATCH", f"/datasets/{previous.id}", json={"name": bundle.dataset_name}
        )
    if client.has_dataset(dataset_name=bundle.dataset_name):
        dataset = client.read_dataset(dataset_name=bundle.dataset_name)
    else:
        dataset = client.create_dataset(
            bundle.dataset_name,
            description="Synthetic SmartDesk evaluation questions about fictional NovaTech.",
            metadata=bundle.dataset_metadata,
        )
    existing = {str(e.id) for e in client.list_examples(dataset_id=dataset.id)}
    new_examples = [e for e in bundle.examples if e["id"] not in existing]
    if new_examples:
        client.create_examples(dataset_id=dataset.id, examples=new_examples)

    counts = {"examples": len(new_examples), "runs": 0, "feedback": 0}
    for experiment in bundle.experiments:
        previous_name = experiment.get("previous_name")
        if (
            previous_name
            and not client.has_project(experiment["name"])
            and client.has_project(previous_name)
        ):
            previous = client.read_project(project_name=previous_name)
            client.update_project(previous.id, name=experiment["name"])
        client.create_project(
            experiment["name"],
            reference_dataset_id=dataset.id,
            upsert=True,
            metadata={"synthetic": True, **bundle.provenance},
        )
        for run in experiment["runs"]:
            started = datetime.now(UTC)
            client.create_run(
                "smartdesk_eval_run",
                run["inputs"],
                "chain",
                project_name=experiment["name"],
                id=run["id"],
                outputs=run["outputs"],
                reference_example_id=run["example_id"],
                start_time=started,
                end_time=started + timedelta(milliseconds=run["latency_ms"]),
                extra={"metadata": run["metadata"]},
            )
            counts["runs"] += 1
            for item in run["feedback"]:
                client.create_feedback(
                    run["id"],
                    item["key"],
                    score=item["score"],
                    feedback_id=item["id"],
                    comment=item.get("comment"),
                )
                counts["feedback"] += 1
    return counts


def bundle_counts(bundle: Bundle) -> dict[str, int]:
    runs = [run for experiment in bundle.experiments for run in experiment["runs"]]
    return {
        "examples": len(bundle.examples),
        "experiments": len(bundle.experiments),
        "runs": len(runs),
        "feedback": sum(len(run["feedback"]) for run in runs),
    }


def default_label(path: Path) -> str:
    return path.stem.removeprefix("answers-")
