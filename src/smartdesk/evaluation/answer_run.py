"""UI answer batches reuse the current answer engine and existing scoring/judging tools."""

import hashlib
import json
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langsmith import Client, tracing_context

from smartdesk.app.factory import build_openai_client, chunking_config
from smartdesk.app.service import ApplicationService
from smartdesk.config import Settings
from smartdesk.evaluation.guard import EVALUATION, reference_file, require_approved, text_sha256
from smartdesk.evaluation.judges import (
    load_reference_version,
    load_references,
    plan_judging,
    run_judges,
    run_judges_parallel,
    unapproved_references,
)
from smartdesk.evaluation.publish import build_bundle, publish_bundle
from smartdesk.evaluation.routing_run import ROOT, RoutingRuns
from smartdesk.evaluation.scoring import load_results, score_run
from smartdesk.observability.logging import LOGGER_NAME
from smartdesk.retrieval.index import expectations_for, load_chunks
from smartdesk.tools.eval_answers import Case, Run, _Capture, _record, cost, label, load_cases

DATASETS = {
    "RAG evaluation 2 · 12 questions": EVALUATION / "rag-eval-2-set.yaml",
    "Pilot · 12 questions": EVALUATION / "pilot-set.yaml",
    "Answer quality ? 60 questions": EVALUATION / "answer-quality-60.yaml",
}

_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="smartdesk-answer-eval")
_JOBS: dict[tuple[str, str, str], Future] = {}
_JOBS_LOCK = threading.Lock()


def launch_job(owner: str, run_id: str, stage: str, work: Callable[[], object]) -> bool:
    """Keep paid work outside Streamlit's rerunnable script; deduplicate before submission."""
    with _JOBS_LOCK:
        key = (owner, run_id, stage)
        if key in _JOBS:
            return False
        _JOBS[key] = _EXECUTOR.submit(work)
        return True


def job_active(owner: str, run_id: str, stage: str = "generation") -> bool:
    with _JOBS_LOCK:
        future = _JOBS.get((owner, run_id, stage))
        return future is not None and not future.done()


def job_error(owner: str, run_id: str, stage: str = "generation") -> str | None:
    with _JOBS_LOCK:
        future = _JOBS.get((owner, run_id, stage))
        if future is None or not future.done():
            return None
        error = future.exception()
        return type(error).__name__ if error else None


def approved_cases(path: Path) -> list[Case]:
    if path not in DATASETS.values():
        raise ValueError("Unsupported answer dataset")
    require_approved(path, "evaluate")
    return load_cases(path)


def score_rows(path: Path, runs: list[Run]) -> list[dict[str, Any]]:
    cases = {c.id: c for c in approved_cases(path)}
    refs = load_references(reference_file(path))
    return [
        dict(
            asdict(r),
            scores=score_run(
                cases[r.case_id],
                r,
                partial_only=refs[r.case_id].basis == "partial_only"
                if r.case_id in refs
                else False,
            ),
        )
        for r in runs
    ]


def result_file(run_id: str) -> Path:
    # IDs are UI-generated hex tokens, never user-supplied filesystem paths.
    if len(run_id) != 32 or any(c not in "0123456789abcdef" for c in run_id):
        raise ValueError("Invalid run ID")
    folder = ROOT / "eval-runs" / f"answer-ui-{run_id}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "answers.json"


def generate_answers(
    store: RoutingRuns,
    run_id: str,
    owner: str,
    source: ApplicationService,
    settings: Settings,
    dataset: Path,
    size: int,
    max_calls: int,
    max_cost: float,
    progress: Callable[[int, int], object],
    *,
    workers: int = 1,
    automatic: bool = False,
) -> bool:
    workers = min(max(workers, 1), 2)
    cases = approved_cases(dataset)[:size]
    if not cases or len(cases) != size:
        raise ValueError("Invalid answer batch size")
    expected = expectations_for(
        settings.kb_dir, settings.embedding_model or "", chunking_config(settings)
    )
    manifest = json.loads((settings.index_dir / "manifest.json").read_text(encoding="utf-8"))
    if manifest["kb_fingerprint"] != expected.kb_fingerprint:
        raise ValueError("KB source and loaded index differ; rebuild before evaluating")
    config = settings.retrieval_mode + ("+rerank" if settings.rerank else "")
    if settings.retrieval_passage_order == "rank":
        config += "@rank"
    payload: dict[str, Any] = {
        "dataset": dataset.name,
        "model": settings.chat_model,
        "retrieval_pipeline": {
            "sparse_backend": settings.sparse_backend,
            "rerank_provider": settings.rerank_provider,
            "passage_order": settings.retrieval_passage_order,
        },
        "total": size,
        "status": "running",
        "results": [],
        "judges": [],
        "generation_workers": workers,
        "automatic_evaluation": automatic,
        "pipeline_status": "generating" if automatic else None,
        "generation_call_limit": max_calls,
        "generation_cost_threshold": max_cost,
        "created": datetime.now(UTC).isoformat(),
        "report": {
            "set": str(dataset),
            "configs": [config],
            "repeats": 1,
            "runs": [],
            "manifest": {
                "kb_fingerprint": expected.kb_fingerprint,
                "set_sha256": text_sha256(dataset),
                "models": [settings.chat_model, settings.fallback_model],
                "sparse_backend": settings.sparse_backend,
                "reranker": "BAAI/bge-reranker-base"
                if settings.rerank and settings.rerank_provider == "bge"
                else settings.rerank_provider,
                "passage_order": settings.retrieval_passage_order,
            },
            "complete": False,
        },
    }
    if not store.start(run_id, owner, payload):
        return False
    file = result_file(run_id)
    runs: list[Run] = []

    def persist() -> None:
        payload["report"]["runs"] = [asdict(r) for r in runs]
        payload["results"] = score_rows(dataset, runs)
        store.save(run_id, owner, payload)
        file.write_text(json.dumps(payload["report"], indent=2), encoding="utf-8")

    logger = logging.getLogger(LOGGER_NAME)
    previous_level = logger.level
    logger.setLevel(logging.INFO)

    def evaluate_case(case):
        # Each worker owns its workflow/session and captures only its own model usage.
        capture = _Capture()
        ident = threading.get_ident()
        capture.addFilter(lambda record: record.thread == ident)
        logger.addHandler(capture)
        service = None
        session = None
        run = Run(case.id, case.group, config, 1)
        started = time.perf_counter()
        try:
            service = source.evaluation_service()
            session = service.start_session()
            reply = service.send_message(session, case.query)
            run.reply_text = reply.text
            run.reply_start = " ".join(reply.text.split())[:160]
            run.cited_documents = sorted({c.document_id for c in reply.citations})
            run.offer_open = service.session_view(session).offer_open
        except Exception as exc:
            run.error = type(exc).__name__
        finally:
            if service is not None and session is not None:
                service.end_session(session)
            logger.removeHandler(capture)
        run.latency_ms = round((time.perf_counter() - started) * 1000, 1)
        _record(run, capture.events)
        run.label = label(case, run)
        return run

    try:
        preparation = time.perf_counter()
        source.prepare_evaluation()
        payload["local_model_preparation_ms"] = round((time.perf_counter() - preparation) * 1000, 1)
        consecutive_errors = 0
        position = 0
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="answer-case") as pool:
            while position < len(cases):
                totals: dict[str, list[int]] = {}
                for previous in runs:
                    for model, tokens in previous.tokens.items():
                        target = totals.setdefault(model, [0, 0])
                        target[0] += tokens[0]
                        target[1] += tokens[1]
                spent = cost(totals)
                calls = sum(r.llm_calls for r in runs)
                if calls >= max_calls or (spent is not None and spent >= max_cost):
                    payload["stop_reason"] = "Generation call/cost threshold reached"
                    break
                if runs and spent is None:
                    payload["stop_reason"] = "Unknown model price; cannot enforce cost threshold"
                    break
                # First measure one question, then admit at most two per wave. Reserve the
                # largest observed cost/call count; actual in-flight costs can still exceed it.
                width = workers if runs else 1
                largest_calls = max((r.llm_calls for r in runs), default=1) or 1
                width = min(width, max(1, (max_calls - calls) // largest_calls))
                largest_cost = max((cost(r.tokens) or 0 for r in runs), default=0)
                if largest_cost and spent is not None:
                    width = min(width, max(1, int((max_cost - spent) / largest_cost)))
                batch = cases[position : position + width]
                position += len(batch)
                futures = [pool.submit(evaluate_case, case) for case in batch]
                for future in as_completed(futures):
                    run = future.result()
                    consecutive_errors = consecutive_errors + 1 if run.error else 0
                    runs.append(run)
                    persist()
                    progress(len(runs), size)
                if consecutive_errors >= 3:
                    payload["stop_reason"] = "Three consecutive model errors"
                    break
        payload["report"]["complete"] = len(runs) == size
        payload["status"] = "completed" if len(runs) == size else "partial"
    except BaseException as exc:
        payload.update(status="interrupted", error=type(exc).__name__)
        if not isinstance(exc, Exception):
            raise
    finally:
        logger.setLevel(previous_level)
        persist()
    return True


def judging_plan(run: dict[str, Any], settings: Settings):
    dataset = EVALUATION / run["dataset"]
    approved_cases(dataset)
    require_approved(dataset, "judge")
    references = load_references(reference_file(dataset))
    if unapproved_references({r["case_id"] for r in run["report"]["runs"]}, references):
        raise ValueError("Reference labels are not approved for judging")
    _, chunks = load_chunks(settings.kb_dir, chunking_config(settings))
    fingerprint = expectations_for(
        settings.kb_dir, "unused", chunking_config(settings)
    ).kb_fingerprint
    return plan_judging(
        approved_cases(dataset),
        [Run(**r) for r in run["report"]["runs"]],
        references,
        {c.chunk_id: c.text for c in chunks},
        kb_matches=run["report"]["manifest"]["kb_fingerprint"] == fingerprint,
    )


def judge_answers(
    store: RoutingRuns,
    owner: str,
    run: dict[str, Any],
    settings: Settings,
    max_cost: float,
    progress: Callable[[int, int], object],
    *,
    workers: int = 1,
) -> bool:
    plan = judging_plan(run, settings)
    if not plan.tasks or not store.claim_stage(run["id"], owner, "judging"):
        return False
    run["judge_total"] = len(plan.tasks)
    run["judge_status"] = "running"
    run["judge_estimated_cost"] = plan.estimated_cost_usd
    store.save(run["id"], owner, run)
    try:
        configured = settings.openai()
        client = build_openai_client(configured.api_key, configured.timeout_seconds)

        def record(result) -> None:
            run["judges"].append(asdict(result))
            store.save(run["id"], owner, run)
            progress(len(run["judges"]), len(plan.tasks))

        with tracing_context(enabled=False):
            execute = run_judges_parallel if workers > 1 else run_judges
            _, spent, finished = execute(plan.tasks, client, max_cost=max_cost, on_result=record)
        run.update(
            judge_status="completed"
            if finished and not any(j.get("error") for j in run["judges"])
            else "partial",
            judge_cost=spent,
        )
    except BaseException as exc:
        run.update(judge_status="interrupted", judge_error=type(exc).__name__)
        if not isinstance(exc, Exception):
            raise
    finally:
        store.save(run["id"], owner, run)
    return True


def publish_answers(
    store: RoutingRuns, owner: str, run: dict[str, Any], settings: Settings
) -> None:
    dataset = EVALUATION / run["dataset"]
    require_approved(dataset, "publish")
    refs_path = reference_file(dataset)
    refs = load_references(refs_path)
    wanted = {r["case_id"] for r in run["report"]["runs"]}
    if unapproved_references(wanted, refs):
        raise ValueError("Reference labels are not approved for publishing")
    if settings.langsmith_api_key is None:
        raise ValueError("LangSmith is not configured")
    file = result_file(run["id"])
    file.write_text(json.dumps(run["report"], indent=2), encoding="utf-8")
    fingerprint = expectations_for(
        settings.kb_dir, "unused", chunking_config(settings)
    ).kb_fingerprint
    scores = {
        (r["judge"], r["config"], r["case_id"], r["repeat"]): r["score"]
        for r in run["judges"]
        if r["score"] is not None and not r.get("error")
    }
    bundle = build_bundle(
        load_results(file),
        [c for c in approved_cases(dataset) if c.id in wanted],
        refs,
        label=f"answer-ui-{run['id']}",
        current_kb_fingerprint=fingerprint,
        judge_scores=scores,
        reference_version=load_reference_version(refs_path),
    )
    if dataset.name == "answer-quality-60.yaml":
        bundle = replace(
            bundle,
            dataset_name="smartdesk-eval-answer-quality",
            dataset_metadata={
                **bundle.dataset_metadata,
                "previous_dataset_name": bundle.dataset_name,
            },
        )
    bundle = replace(
        bundle,
        experiments=[
            {
                **experiment,
                "previous_name": experiment["name"],
                "name": f"Answer Quality - {len(experiment['runs'])} questions - {run['id'][:8]}",
            }
            for experiment in bundle.experiments
        ],
        provenance={
            **bundle.provenance,
            "judge_calibration": "uncalibrated",
            "source_answer_run_id": run["id"],
        },
    )
    client = Client(
        api_key=settings.langsmith_api_key.get_secret_value(), api_url=settings.langsmith_endpoint
    )
    with tracing_context(enabled=False):
        publish_bundle(bundle, client, application_project=settings.langsmith_project)
        client.flush()
        dataset_record = client.read_dataset(dataset_name=bundle.dataset_name)
        project = client.read_project(project_name=bundle.experiments[0]["name"])
        examples = list(client.list_examples(dataset_id=dataset_record.id))
        version = max(e.modified_at or e.created_at for e in examples).isoformat()
        client.update_project(
            project.id,
            metadata={**project.metadata, "dataset_version": version, "dataset_splits": ["base"]},
            end_time=datetime.now(UTC),
        )
        verify_answer_upload(client, bundle)
        run["langsmith_verified"] = True
        run["langsmith_receipt"] = {
            "predictions": sum(len(e["runs"]) for e in bundle.experiments),
            "scores": sum(len(r["feedback"]) for e in bundle.experiments for r in e["runs"]),
            "verified_at": datetime.now(UTC).isoformat(),
        }
        run["langsmith_url"] = project.url
        store.save(run["id"], owner, run)


def sync_answer_runs(
    store: RoutingRuns, owner: str, settings: Settings, retry_id: str | None = None
) -> None:
    """Sync saved generation/judge results once per revision; never rerun paid models."""
    if settings.langsmith_api_key is None:
        return
    for run in store.list_for(owner):
        if (
            not run["results"]
            or run["status"] == "running"
            or run.get("judge_status") == "running"
            or job_active(owner, run["id"])
            or job_active(owner, run["id"], "judging")
        ):
            continue
        digest = answer_revision(run)
        if run.get("langsmith_revision") == digest:
            continue
        if run.get("langsmith_failed_revision") == digest and retry_id != run["id"]:
            continue
        try:
            publish_answers(store, owner, run, settings)
            run["langsmith_revision"] = digest
            run["langsmith_sync"] = "published"
            if run.get("automatic_evaluation"):
                run["pipeline_status"] = (
                    "completed"
                    if run["status"] == "completed"
                    and run.get("judge_status") in {"completed", "not_applicable"}
                    else "partial"
                )
            run.pop("langsmith_failed_revision", None)
            run.pop("langsmith_error", None)
        except Exception as exc:
            run.update(
                langsmith_failed_revision=digest,
                langsmith_sync="failed",
                langsmith_error=type(exc).__name__,
            )
        store.save(run["id"], owner, run)


def run_answer_evaluation(
    store: RoutingRuns,
    run_id: str,
    owner: str,
    source: ApplicationService,
    settings: Settings,
    dataset: Path,
    size: int,
    max_calls: int,
    max_cost: float,
    judge_max_cost: float = 0.25,
) -> bool:
    """One explicitly approved generation -> judging -> verified upload job."""
    generation_started = time.perf_counter()
    started = generate_answers(
        store,
        run_id,
        owner,
        source,
        settings,
        dataset,
        size,
        max_calls,
        max_cost,
        lambda *a: None,
        workers=2,
        automatic=True,
    )
    if not started:
        return False
    run = next(r for r in store.list_for(owner) if r["id"] == run_id)
    run["stage_times_ms"] = {
        "generation": round((time.perf_counter() - generation_started) * 1000, 1)
    }
    try:
        if not run["results"] or run["status"] == "interrupted":
            run["pipeline_status"] = "generation_incomplete"
            return True
        run["pipeline_status"] = "judging"
        judge_started = time.perf_counter()
        store.save(run_id, owner, run)
        if not judge_answers(
            store, owner, run, settings, judge_max_cost, lambda *a: None, workers=2
        ) and not run.get("judge_status"):
            run.update(judge_status="not_applicable", judge_total=0)
        run["stage_times_ms"]["judging"] = round((time.perf_counter() - judge_started) * 1000, 1)
        run["pipeline_status"] = "uploading"
        store.save(run_id, owner, run)
        if settings.langsmith_api_key is None:
            run.update(pipeline_status="upload_pending", langsmith_sync="not_configured")
            return True
        upload_started = time.perf_counter()
        publish_answers(store, owner, run, settings)
        run["stage_times_ms"]["upload"] = round((time.perf_counter() - upload_started) * 1000, 1)
        run.update(
            langsmith_revision=answer_revision(run),
            langsmith_sync="published",
            pipeline_status="completed"
            if run["status"] == "completed"
            and run.get("judge_status") in {"completed", "not_applicable"}
            else "partial",
        )
        run.pop("langsmith_failed_revision", None)
    except Exception as exc:
        failed_stage = run.get("pipeline_status")
        run.update(pipeline_status="needs_attention", pipeline_error=type(exc).__name__)
        if failed_stage == "uploading":
            run.update(langsmith_sync="failed", langsmith_failed_revision=answer_revision(run))
    finally:
        store.save(run_id, owner, run)
    return True


def answer_revision(run):
    return hashlib.sha256(
        json.dumps(
            {"report": run["report"], "judges": run["judges"], "schema": 2},
            sort_keys=True,
        ).encode()
    ).hexdigest()


def verify_answer_upload(client, bundle):
    expected_runs = {r["id"] for e in bundle.experiments for r in e["runs"]}
    expected_scores = {
        f["id"]: f["score"] for e in bundle.experiments for r in e["runs"] for f in r["feedback"]
    }
    for attempt in range(3):
        actual_runs = {
            str(r.id) for e in bundle.experiments for r in client.list_runs(project_name=e["name"])
        }
        actual_scores = {
            str(f.id): f.score for f in client.list_feedback(run_ids=list(expected_runs))
        }
        if expected_runs <= actual_runs and all(
            ident in actual_scores
            and actual_scores[ident] is not None
            and abs(actual_scores[ident] - score) < 0.0001
            for ident, score in expected_scores.items()
        ):
            return
        if attempt < 2:
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError("LangSmith read-back did not confirm all predictions and scores")
