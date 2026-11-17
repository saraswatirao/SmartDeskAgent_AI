"""Retrieval diagnostics, owner-scoped checkpoints, and idempotent saved-result upload."""

import time
from collections import defaultdict
from datetime import UTC, datetime
from itertools import zip_longest
from typing import Any

from langsmith import Client, tracing_context

from smartdesk.evaluation.answer_run import verify_answer_upload
from smartdesk.evaluation.guard import EVALUATION, require_approved, text_sha256
from smartdesk.evaluation.publish import Bundle, _identity, publish_bundle
from smartdesk.tools.eval_retrieval import load_questions

DATASET = EVALUATION / "retrieval-checks-v1.yaml"


def questions():
    require_approved(DATASET, "evaluate")
    groups = defaultdict(list)
    for question in load_questions(DATASET):
        groups[(question.group, category(question.relevant))].append(question)
    return [q for batch in zip_longest(*groups.values()) for q in batch if q is not None]


def category(relevant):
    names = {"HR": "HR", "IT": "IT", "ON": "Onboarding", "PAY": "Payroll"}
    domains = {names[c.split("-")[0]] for c in relevant if c.split("-")[0] in names}
    return next(iter(domains)) if len(domains) == 1 else "Mixed" if domains else "Unsupported"


def rank_scores(hits, relevant):
    ids = [h["id"] for h in hits]
    rank = next((i for i, cid in enumerate(ids, 1) if cid in relevant), None)
    return {
        "Hit@1": float(rank == 1),
        "Hit@3": float(rank is not None and rank <= 3),
        "Recall@3": len(set(ids[:3]) & set(relevant)) / len(relevant) if relevant else None,
        "MRR": 1 / rank if rank else 0.0,
    }


def averages(rows, stage):
    applicable = [r for r in rows if r["expected"] and not r.get("error") and stage in r["stages"]]
    return {
        metric: sum(rank_scores(r["stages"][stage], r["expected"])[metric] for r in applicable)
        / len(applicable)
        if applicable
        else None
        for metric in ("Hit@1", "Hit@3", "Recall@3", "MRR")
    }


def headline(rows):
    supported = [r for r in rows if r["expected"]]
    gaps = [r for r in rows if not r["expected"]]
    success = sum(
        not r.get("error")
        and (
            (
                r["accepted"]
                and bool(set(r["expected"]) & {h["id"] for h in r["stages"]["Current pipeline"]})
            )
            if r["expected"]
            else not r["accepted"]
        )
        for r in rows
    )
    return {
        "Retrieval success": success / len(rows) if rows else None,
        "Reranked Hit@3": averages(rows, "Reranking")["Hit@3"],
        "False rejection rate": sum(not r["accepted"] and not r.get("error") for r in supported)
        / len(supported)
        if supported
        else None,
        "Correct rejection rate": sum(not r["accepted"] and not r.get("error") for r in gaps)
        / len(gaps)
        if gaps
        else None,
    }


def run_batch(store, token, owner, service, settings, size, update):
    selected = questions()[:size]
    payload = {
        "status": "running",
        "total": len(selected),
        "results": [],
        "dataset_sha256": text_sha256(DATASET),
        "configuration": {
            "mode": settings.retrieval_mode,
            "rerank": settings.rerank,
            "reranker": settings.rerank_provider,
            "embedding": settings.embedding_model,
            "threshold": settings.retrieval_min_score,
            "scope": "global_single_query",
            "sparse_backend": settings.sparse_backend,
        },
    }
    if not store.start(token, owner, payload):
        return
    try:
        service.prepare_evaluation()
        for question in selected:
            started = time.perf_counter()
            row: dict[str, Any] = dict(
                id=question.id,
                question=question.query,
                expected=list(question.relevant),
                category=category(question.relevant),
                stages={},
                accepted=False,
                error=None,
            )
            try:
                stages = service.retrieval_evaluation(question.query)
                row["stages"] = {
                    name: [
                        {
                            "id": h.chunk.chunk_id,
                            "text": h.chunk.text,
                            "cosine": h.score if name != "BM25 search" else None,
                            "rank_score": h.rank_score,
                        }
                        for h in hits
                    ]
                    for name, hits in stages.items()
                }
                row["accepted"] = (
                    bool(stages["Current pipeline"])
                    and max(h.score for h in stages["Current pipeline"])
                    >= settings.retrieval_min_score
                )
            except Exception as exc:
                row["error"] = type(exc).__name__
            row["latency_ms"] = (time.perf_counter() - started) * 1000
            payload["results"].append(row)
            store.save(token, owner, payload)
            update(len(payload["results"]), len(selected))
        payload["status"] = (
            "completed" if not any(r["error"] for r in payload["results"]) else "partial"
        )
    except Exception as exc:
        payload.update(status="interrupted", error=type(exc).__name__)
    finally:
        store.save(token, owner, payload)


def bundle_for(run):
    require_approved(DATASET, "publish")
    if run["dataset_sha256"] != text_sha256(DATASET):
        raise ValueError("The saved retrieval labels have changed")
    examples, runs = [], []
    for row in run["results"]:
        example = _identity("retrieval", run["dataset_sha256"], row["id"])
        rid = _identity("retrieval", run["id"], row["id"])
        examples.append(
            dict(
                id=example,
                inputs={"question": row["question"]},
                outputs={"expected_sources": row["expected"]},
            )
        )
        scores = {"retrieval_error": float(bool(row.get("error")))}
        if not row.get("error"):
            scores["retrieval_accepted"] = float(row["accepted"])
            if row["expected"]:
                for stage in row["stages"]:
                    for metric, value in rank_scores(row["stages"][stage], row["expected"]).items():
                        scores[f"{stage.lower().replace(' ', '_')}_{metric.lower()}"] = value
        runs.append(
            dict(
                id=rid,
                example_id=example,
                inputs=examples[-1]["inputs"],
                outputs=row,
                latency_ms=row["latency_ms"],
                metadata=run["configuration"],
                feedback=[
                    dict(id=_identity(rid, key), key=key, score=value)
                    for key, value in scores.items()
                    if value is not None
                ],
            )
        )
    return Bundle(
        "smartdesk-eval-retrieval",
        {"synthetic": True},
        examples,
        [{"name": f"smartdesk-eval-retrieval-{run['id'][:8]}", "runs": runs}],
        {"dataset_sha256": run["dataset_sha256"], **run["configuration"]},
    )


def sync_runs(store, owner, settings, retry_id=None):
    if settings.langsmith_api_key is None:
        return
    for run in store.list_for(owner):
        if (
            run["status"] == "running"
            or not run["results"]
            or run.get("langsmith_sync") == "published"
        ):
            continue
        if run.get("langsmith_sync") == "failed" and retry_id != run["id"]:
            continue
        try:
            bundle = bundle_for(run)
            client = Client(
                api_key=settings.langsmith_api_key.get_secret_value(),
                api_url=settings.langsmith_endpoint,
            )
            with tracing_context(enabled=False):
                publish_bundle(bundle, client, application_project=settings.langsmith_project)
                client.flush()
                project = client.read_project(project_name=bundle.experiments[0]["name"])
                verify_answer_upload(client, bundle)
                for name, score in headline(run["results"]).items():
                    if score is not None:
                        key = name.lower().replace(" ", "_")
                        client.create_feedback(
                            None,
                            key,
                            score=score,
                            project_id=project.id,
                            feedback_id=_identity("retrieval-summary", run["id"], key),
                        )
                dataset = client.read_dataset(dataset_name=bundle.dataset_name)
                examples = list(client.list_examples(dataset_id=dataset.id))
                version = max(e.modified_at or e.created_at for e in examples).isoformat()
                client.update_project(
                    project.id,
                    end_time=datetime.now(UTC),
                    metadata={
                        **(project.metadata or {}),
                        "dataset_version": version,
                        "dataset_splits": ["base"],
                    },
                )
            run.update(langsmith_sync="published", langsmith_url=project.url)
            run.pop("langsmith_error", None)
        except Exception as exc:
            run.update(langsmith_sync="failed", langsmith_error=type(exc).__name__)
        store.save(run["id"], owner, run)
