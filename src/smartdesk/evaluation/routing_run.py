"""Routing-only batches: classifier calls, owner-scoped results, no ticketing dependency."""

import hashlib
import json
import sqlite3
import time
from collections import defaultdict
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from smartdesk.conversation import Turn
from smartdesk.evaluation.guard import require_approved, text_sha256
from smartdesk.llm.provider import LLMProvider
from smartdesk.routing.intents import CLASSIFIER_INSTRUCTIONS, Domain, Intent, classify

ROOT = Path(__file__).resolve().parents[3]
DATASET = ROOT / "evaluation/routing-synthetic-v1.yaml"


class RoutingCase(BaseModel):
    id: str
    group: str
    query: str
    expected_intent: Intent
    expected_domain: Domain
    history: list[dict[str, str]] = []


def load_cases() -> list[RoutingCase]:
    require_approved(DATASET, "evaluate")
    data = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    cases = [RoutingCase.model_validate(row) for row in data["cases"]]
    if len({case.id for case in cases}) != len(cases):
        raise ValueError("Duplicate routing case IDs")
    for case in cases:
        if any(
            t.get("role") not in {"employee", "assistant"} or not t.get("content")
            for t in case.history
        ):
            raise ValueError("Invalid conversation history")
    # Round-robin sampling includes different categories even in smaller batches.
    groups: dict[str, list[RoutingCase]] = defaultdict(list)
    for case in cases:
        groups[case.group].append(case)
    return [
        group[i]
        for i in range(max(map(len, groups.values())))
        for group in groups.values()
        if i < len(group)
    ]


class RoutingRuns:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS routing_runs (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
                payload TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS evaluation_stages (
                run_id TEXT NOT NULL, owner TEXT NOT NULL, stage TEXT NOT NULL,
                PRIMARY KEY(run_id, owner, stage))""")

    def claim_stage(self, run_id: str, owner: str, stage: str) -> bool:
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            return (
                db.execute(
                    "INSERT OR IGNORE INTO evaluation_stages VALUES(?,?,?)", (run_id, owner, stage)
                ).rowcount
                == 1
            )

    def start(self, run_id: str, owner: str, payload: dict[str, Any]) -> bool:
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            return (
                db.execute(
                    "INSERT OR IGNORE INTO routing_runs(id,owner,payload) VALUES(?,?,?)",
                    (run_id, owner, json.dumps(payload)),
                ).rowcount
                == 1
            )

    def save(self, run_id: str, owner: str, payload: dict[str, Any]) -> None:
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute(
                "UPDATE routing_runs SET payload=? WHERE id=? AND owner=?",
                (json.dumps(payload), run_id, owner),
            )

    def list_for(self, owner: str) -> list[dict[str, Any]]:
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            rows = db.execute(
                "SELECT id,created,payload FROM routing_runs WHERE owner=? "
                "ORDER BY created DESC,rowid DESC",
                (owner,),
            ).fetchall()
        return [
            dict(json.loads(payload), id=run_id, created=created)
            for run_id, created, payload in rows
        ]


def run_batch(
    store: RoutingRuns,
    run_id: str,
    owner: str,
    cases: list[RoutingCase],
    model: str,
    make_llm: Callable[[], LLMProvider],
    progress: Callable[[int, int], None],
) -> bool:
    payload: dict[str, Any] = {
        "dataset": DATASET.name,
        "dataset_sha256": text_sha256(DATASET),
        "classifier_sha256": hashlib.sha256(CLASSIFIER_INSTRUCTIONS.encode()).hexdigest(),
        "model": model,
        "total": len(cases),
        "status": "running",
        "results": [],
        "scope": "Classifier intent/domain; does not execute specialist agents or ticket workflows",
    }
    if not store.start(run_id, owner, payload):
        return False
    try:
        llm = make_llm()
        consecutive_errors = 0
        for case in cases:
            started = time.perf_counter()
            row: dict[str, Any] = {
                "id": case.id,
                "group": case.group,
                "question": case.query,
                "expected_intent": case.expected_intent,
                "expected_domain": case.expected_domain,
            }
            try:
                history = [Turn(role=t["role"], content=t["content"]) for t in case.history]  # type: ignore[arg-type]
                actual = classify(llm, [*history, Turn("employee", case.query)])
                row.update(
                    actual_intent=actual.intent,
                    actual_domain=actual.domain,
                    intent_correct=actual.intent == case.expected_intent,
                    domain_correct=actual.domain == case.expected_domain,
                )
                consecutive_errors = 0
            except Exception as exc:
                row.update(error=type(exc).__name__, intent_correct=False, domain_correct=False)
                consecutive_errors += 1
            row["latency_seconds"] = round(time.perf_counter() - started, 3)
            payload["results"].append(row)
            store.save(run_id, owner, payload)
            progress(len(payload["results"]), len(cases))
            if consecutive_errors >= 3:
                raise RuntimeError("Stopped after three consecutive model errors")
        payload["status"] = "completed"
    except Exception as exc:
        payload.update(status="interrupted", error=type(exc).__name__)
    finally:
        store.save(run_id, owner, payload)
    return True
