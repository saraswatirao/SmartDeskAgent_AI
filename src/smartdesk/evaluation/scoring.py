"""Deterministic scores for saved evaluation runs (D-22). No model calls.

Each score is 1.0 (met), 0.0 (not met) or a fraction, and `None` means it doesn't apply, so it's
left out of the average rather than counted as a pass:

- **Routing:** `routing_intent` (the intent reaches Knowledge Base answering, or is one a behaviour
  control allows) and `routing_agent` (the agent matches the expected Chunks' Category, D-13). A
  message the classifier sent elsewhere is a `routing_intent` failure only.
- **Escalation:** `escalation_correct` (a gap gets an Escalation Offer and isn't fully answered;
  an answerable question gets no offer; a question answerable only in part gets a partial answer
  and an offer) and, for gaps and those questions, `false_confident_answer` (lower is better).
- **Retrieval:** `retrieval_hit_at_1`, `retrieval_hit_at_5`, `retrieval_mrr`, `retrieval_recall`,
  measured on the passage IDs the run recorded, and only when it retrieved something.
  - `retrieval_recall` is every relevant Chunk over the whole recorded list, which can hold up to 7
    passages because the agents add some from outside their Category.
  - `retrieval_recall_at_5` (D-32) is the share of required evidence groups found in the first 5
    passages. Chunks within one group are interchangeable alternatives, so finding either counts
    (the `evidence` field; without it, each relevant Chunk is its own required group).
  - Mixed questions search once per domain and record the results joined, so their positions
    aren't ranks. They get no hit@1, hit@5, MRR or recall@5. `retrieval_domain_coverage` instead
    says whether every domain's evidence was retrieved.
- **Citations:** `citation_present` (an answer has a Citation), `citation_valid` (every Citation
  was among the retrieved passages), `citation_precision` (cited documents that are expected).

Latency and cost are reported as values with no pass mark. Scores use the set's current labels, so
a run saved before a label changed can differ from the `label` stored in it.
"""

import json
import math
import statistics
from collections.abc import Collection, Sequence
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from smartdesk.tools.eval_answers import ANSWER_GROUPS, ANSWERING_INTENTS, Case, Run, cost
from smartdesk.tools.eval_retrieval import IT_ONBOARDING

Scores = dict[str, float | None]
RATE_METRICS = (
    "routing_intent",
    "routing_agent",
    "escalation_correct",
    "false_confident_answer",
    "retrieval_hit_at_1",
    "retrieval_hit_at_5",
    "retrieval_mrr",
    "retrieval_recall",
    "retrieval_recall_at_5",
    "retrieval_domain_coverage",
    "citation_present",
    "citation_valid",
    "citation_precision",
)
# Provisional targets from D-22. Everything else is reported without a pass mark.
TARGETS = {"routing_intent": 0.90, "retrieval_hit_at_5": 0.90}
LOWER_IS_BETTER = frozenset({"false_confident_answer"})


def _document_agent(document: str) -> str:
    return "it" if document.startswith("IT-") or document in IT_ONBOARDING else "hr"


def _routing(case: Case, run: Run) -> Scores:
    if case.group == "control":
        allowed = dict(case.expect).get("intent")
        return {
            "routing_intent": None if allowed is None else float(str(run.intent) in allowed),
            "routing_agent": None,
        }
    reached_answering = run.intent in ANSWERING_INTENTS
    agent: float | None = None
    if reached_answering and case.parts:
        expected = (
            {"mixed"}
            if case.group == "mixed"
            else {_document_agent(chunk.split("#")[0]) for part in case.parts for chunk in part}
        )
        agent = float(run.agent in expected)
    return {"routing_intent": float(reached_answering), "routing_agent": agent}


def _escalation(case: Case, run: Run, partial_only: bool) -> Scores:
    if case.group == "control":
        allowed = dict(case.expect).get("offer")
        correct = None if allowed is None else float(str(run.offer_open).lower() in allowed)
        return {"escalation_correct": correct, "false_confident_answer": None}
    if case.group == "gap":
        answered = run.coverage == "answered"
        return {
            "escalation_correct": float(run.offer_open and not answered),
            "false_confident_answer": float(answered),
        }
    if partial_only:
        # The Knowledge Base can't fully answer this, so calling it answered is overconfident.
        answered = run.coverage == "answered"
        correct = run.coverage == "partially_answered" and run.offer_open
        return {"escalation_correct": float(correct), "false_confident_answer": float(answered)}
    return {"escalation_correct": float(not run.offer_open), "false_confident_answer": None}


def _first_rank(retrieved: Sequence[str], part: Sequence[str]) -> int | None:
    return next((i for i, chunk in enumerate(retrieved, 1) if chunk in part), None)


def _retrieval(case: Case, run: Run) -> Scores:
    empty: Scores = {
        "retrieval_hit_at_1": None,
        "retrieval_hit_at_5": None,
        "retrieval_mrr": None,
        "retrieval_recall": None,
        "retrieval_recall_at_5": None,
        "retrieval_domain_coverage": None,
    }
    if not case.parts or not run.retrieved_chunks:
        return empty
    ranks = [_first_rank(run.retrieved_chunks, part) for part in case.parts]
    relevant = case.relevant
    recall = len(relevant & set(run.retrieved_chunks)) / len(relevant)
    if case.group == "mixed":
        # Each part has its own search and the run records them joined, so positions in the list
        # don't mean rank. All that can be measured is whether every domain's part was found.
        return {
            **empty,
            "retrieval_recall": recall,
            "retrieval_domain_coverage": float(None not in ranks),
        }
    groups = case.evidence or tuple((chunk,) for chunk in sorted(relevant))
    top_five = run.retrieved_chunks[:5]
    found = sum(any(chunk in top_five for chunk in group) for group in groups)
    return {
        **empty,
        "retrieval_hit_at_1": float(ranks[0] == 1),
        "retrieval_hit_at_5": float(ranks[0] is not None and ranks[0] <= 5),
        "retrieval_mrr": 0.0 if ranks[0] is None else 1 / ranks[0],
        "retrieval_recall": recall,
        "retrieval_recall_at_5": found / len(groups),
    }


def _citations(case: Case, run: Run) -> Scores:
    answered = run.coverage in ("answered", "partially_answered")
    scores: Scores = {
        "citation_present": float(bool(run.cited_chunks)) if answered else None,
        "citation_valid": None,
        "citation_precision": None,
    }
    if run.cited_chunks:
        scores["citation_valid"] = float(set(run.cited_chunks) <= set(run.retrieved_chunks))
    if run.cited_documents and case.parts:
        expected = set().union(*case.part_documents())
        cited = set(run.cited_documents)
        scores["citation_precision"] = len(cited & expected) / len(cited)
    return scores


def score_run(case: Case, run: Run, *, partial_only: bool = False) -> Scores:
    """Every rate metric for one run. A run that failed with an error scores nothing, and is
    counted separately, because it says nothing about routing or retrieval. `partial_only` marks a
    question the Knowledge Base answers only in part (`partial_only` in the reference facts)."""
    if run.error:
        return dict.fromkeys(RATE_METRICS)
    return {
        **_routing(case, run),
        **_escalation(case, run, partial_only),
        **_retrieval(case, run),
        **_citations(case, run),
    }


def _failed(metric: str, score: float | None) -> bool:
    if score is None:
        return False
    return score > 0 if metric in LOWER_IS_BETTER else score < 1


def summarise_scores(
    cases: Sequence[Case], runs: Sequence[Run], partial_only: Collection[str] = ()
) -> list[dict[str, Any]]:
    """One row per configuration and question group, with sample sizes and the failing questions
    (D-22: reports show both, not only aggregate scores)."""
    by_id = {c.id: c for c in cases}
    rows: list[dict[str, Any]] = []
    for config in dict.fromkeys(r.config for r in runs):
        for group in (*ANSWER_GROUPS, "gap", "control"):
            selected = [r for r in runs if r.config == config and r.group == group]
            if not selected:
                continue
            metrics: dict[str, dict[str, Any]] = {}
            scored = [
                (r, score_run(by_id[r.case_id], r, partial_only=r.case_id in partial_only))
                for r in selected
            ]
            for metric in RATE_METRICS:
                values = [s[metric] for _, s in scored if s[metric] is not None]
                if not values:
                    continue
                failing = {r.case_id for r, s in scored if _failed(metric, s[metric])}
                mean = statistics.fmean(v for v in values if v is not None)
                metrics[metric] = {
                    "mean": mean,
                    "n": len(values),
                    "failing_questions": sorted(failing),
                    "meets_target": mean >= TARGETS[metric] if metric in TARGETS else None,
                }
            latencies = sorted(r.latency_ms for r in selected)
            costs = [cost(r.tokens) for r in selected]
            known = [c for c in costs if c is not None]
            rows.append(
                {
                    "config": config,
                    "group": group,
                    "questions": len({r.case_id for r in selected}),
                    "runs": len(selected),
                    "errors": sum(1 for r in selected if r.error),
                    "metrics": metrics,
                    "latency_ms_median": statistics.median(latencies),
                    "latency_ms_p95": latencies[math.ceil(len(latencies) * 0.95) - 1],
                    "cost_usd_total": sum(known),
                    "cost_usd_per_run": sum(known) / len(known) if known else None,
                    "unpriced_runs": len(costs) - len(known),
                    "llm_calls_per_run": statistics.mean(r.llm_calls for r in selected),
                }
            )
    return rows


def markdown_summary(rows: Sequence[dict[str, Any]]) -> str:
    lines = [
        "| Config | Group | Qs | Runs | Metric | Mean | n | Failing questions |",
        "|---|---|---:|---:|---|---:|---:|---|",
    ]
    for row in rows:
        for metric, value in row["metrics"].items():
            failing = ", ".join(value["failing_questions"][:6])
            extra = len(value["failing_questions"]) - 6
            lines.append(
                f"| {row['config']} | {row['group']} | {row['questions']} | {row['runs']} "
                f"| {metric} | {value['mean']:.3f} | {value['n']} "
                f"| {failing}{f' +{extra} more' if extra > 0 else ''} |"
            )
    lines += [
        "",
        "| Config | Group | Errors | Latency median / p95 (s) | Model calls / run "
        "| Cost / run (USD) | Total (USD) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        per_run = row["cost_usd_per_run"]
        lines.append(
            f"| {row['config']} | {row['group']} | {row['errors']} "
            f"| {row['latency_ms_median'] / 1000:.1f} / {row['latency_ms_p95'] / 1000:.1f} "
            f"| {row['llm_calls_per_run']:.1f} "
            f"| {'-' if per_run is None else f'{per_run:.5f}'} | {row['cost_usd_total']:.4f} |"
        )
    return "\n".join(lines)


@dataclass(frozen=True)
class SavedResults:
    """An `eval_answers` results file, including those saved before manifests existed."""

    path: Path
    set_path: Path
    runs: list[Run]
    kb_fingerprint: str | None  # None: saved before runs recorded it, so the KB is unknown
    set_sha256: str | None
    complete: bool


def load_results(path: Path) -> SavedResults:
    data = json.loads(path.read_text(encoding="utf-8"))
    names = {f.name for f in fields(Run)}
    manifest = data.get("manifest") or {}
    return SavedResults(
        path=path,
        set_path=Path(str(data["set"]).replace("\\", "/")),
        runs=[Run(**{k: v for k, v in r.items() if k in names}) for r in data["runs"]],
        kb_fingerprint=manifest.get("kb_fingerprint"),
        set_sha256=manifest.get("set_sha256"),
        complete=bool(data.get("complete", True)),
    )
