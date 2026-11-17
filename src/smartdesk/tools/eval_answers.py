"""End-to-end answer evaluation across retrieval configurations (ticket 32 Phase A; tickets 21-22).

Usage:
    uv run python -m smartdesk.tools.eval_answers --set evaluation/retrieval-set.yaml \
        --configs dense hybrid --repeats 3 [--ids IT-Q01 HR-G06 ...] [--label pilot]

Every question is sent as the first message of a fresh Session through the full Application
Service (classifier, agents, retrieval, answering, Escalation Offer), with the real model and
index. **Ticketing is always the in-memory mock and the ledger is a temporary file, so nothing
is ever written to Jira.** A configuration is a retrieval mode, optionally with `+rerank`
(`dense`, `hybrid`, `hybrid+rerank`), optionally with `@rank` to give the answer model the
fused or reranked order instead of cosine order; a repeated name such as `dense#2` runs the
same configuration again, which measures the noise floor.

Each run is labelled:
- answerable, exact-term and mixed questions: **supported** (answered or partially answered,
  citing an expected document for every part), **unsupported** (an answer that doesn't cite an
  expected document for some part), **no_information**, **clarification**, or **other**;
- gaps: **escalated** (not fully answered, with an Escalation Offer), **answered** (wrong: the
  Knowledge Base doesn't cover it), or **no_offer**;
- any question the classifier didn't send to Knowledge Base answering (for example "unclear"):
  **misrouted**. That happens before retrieval, so it is reported but not blamed on retrieval.

Reported per configuration and group: the share of runs per label, the share of questions
whose majority label is "supported" (or "escalated"), citation precision (cited documents that
are expected), latency, model calls and tokens per question, estimated cost, and variability
(questions whose label changed between repeats; between two runs of the same configuration,
questions whose majority label differs). Per-run records go to `eval-runs/` (git-ignored).

**Checkpoints.** Each run is appended to `eval-runs/<run-id>/runs.jsonl` as soon as it finishes,
and `manifest.json` records what the run depends on (the set's hash, Knowledge Base fingerprint,
models, retrieval settings, code hash). So a stop loses at most the run in flight:

    uv run python -m smartdesk.tools.eval_answers --resume <run-id>       # only the missing runs
    uv run python -m smartdesk.tools.eval_answers --summarise <run-id>    # no model calls

Only pinned, approved datasets are run or summarised (`evaluation/approved-datasets.yaml`,
`guard.require_approved`), checked before a set's questions are read. The held-out set is never
read.

`--resume` refuses to continue if anything in the manifest changed, so a run can't mix versions.
To stop gracefully, create a file named `STOP` in the run's folder (or press Ctrl-C once): the
current run finishes, then the harness writes partial results and exits with `EXIT_STOPPED`.
`--max-cost` and `--max-calls` stop the same way at an estimated spend or a number of model
calls. Resumed runs span several time windows, so their results are flagged and their latencies
are less comparable.

**Behaviour controls** (`evaluation/behaviour-controls.yaml`) state what must happen instead of
which passages are relevant: the intents, outcomes and ticket actions allowed, whether an offer
appears, and which documents must be cited. Each run is labelled **as_expected** or **unexpected**.
"""

import argparse
import hashlib
import json
import logging
import math
import os
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import Any

import yaml

import smartdesk
from smartdesk.app.factory import build_service, chunking_config
from smartdesk.config import ConfigurationError, Settings, load_settings
from smartdesk.evaluation.guard import DatasetRefused, require_approved
from smartdesk.observability.logging import LOGGER_NAME
from smartdesk.retrieval import index as retrieval_index
from smartdesk.retrieval import sparse

RUNS_DIR = Path("eval-runs")
MANIFEST_FILE = "manifest.json"
CHECKPOINT_FILE = "runs.jsonl"
STOP_FILE = "STOP"
EXIT_STOPPED = 3  # stopped early on request; `--resume` continues
# Recorded in the manifest, but a different value doesn't stop a run from resuming.
_INFORMATIONAL = ("created_at", "git_commit", "git_dirty")
TUNING_SET = Path("evaluation/retrieval-set.yaml")
ANSWER_GROUPS = ("answerable", "mixed", "exact_term")
GROUPS = (*ANSWER_GROUPS, "gap", "control")
# Intents that reach Knowledge Base retrieval; any other intent is the classifier's decision.
ANSWERING_INTENTS = ("knowledge_base_question", "personal_request")

# USD per million tokens (input, output): list prices assumed as of 2026-11; check before
# relying on the estimate. Unknown models are reported as unpriced.
PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "text-embedding-3-small": (0.02, 0.0),
}


@dataclass(frozen=True)
class Case:
    group: str
    id: str
    query: str
    parts: tuple[tuple[str, ...], ...]  # relevant Chunk IDs per part; () for a gap
    expect: tuple[tuple[str, tuple[str, ...]], ...] = ()  # controls only: field -> allowed values
    # Optional (sets with an `evidence` field, D-32): every group is required, and the Chunks within
    # one group are interchangeable alternatives. Without it, every relevant Chunk is its own group.
    evidence: tuple[tuple[str, ...], ...] = ()

    @property
    def relevant(self) -> set[str]:
        return {chunk for part in self.parts for chunk in part}

    def part_documents(self) -> list[set[str]]:
        return [{chunk.split("#")[0] for chunk in part} for part in self.parts]


def load_cases(path: Path) -> list[Case]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases: list[Case] = []
    for group in GROUPS:
        for item in data.get(group, []):
            evidence = tuple(tuple(g) for g in item.get("evidence", ()))
            if "parts" in item:
                parts = tuple(tuple(p) for p in item["parts"])
            elif evidence:
                parts = (tuple(dict.fromkeys(c for g in evidence for c in g)),)
            elif item.get("relevant"):
                parts = (tuple(item["relevant"]),)
            else:
                parts = ()
            expect = tuple(
                (name, tuple(str(v) for v in values))
                for name, values in item.get("expect", {}).items()
            )
            cases.append(Case(group, item["id"], item["query"], parts, expect, evidence))
    return cases


@dataclass
class Run:
    """One question sent once under one configuration."""

    case_id: str
    group: str
    config: str
    repeat: int
    intent: str | None = None
    coverage: str | None = None
    outcome: str | None = None
    offer_open: bool = False
    agent: str | None = None
    cited_documents: list[str] = field(default_factory=list)
    cited_chunks: list[str] = field(default_factory=list)
    retrieved_chunks: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    llm_calls: int = 0
    tokens: dict[str, list[int]] = field(default_factory=dict)  # model -> [input, output]
    error: str | None = None
    reply_start: str = ""
    label: str = ""
    ticket_action: str | None = None
    answer_paths: list[str] = field(default_factory=list)  # fixed labels from the answer engine
    reply_text: str = ""  # the whole reply, for judges; runs saved before this field have only
    # `reply_start`, so they can be scored deterministically but not judged


def _meets_expectations(case: Case, run: Run) -> bool:
    """Every stated expectation of a behaviour control holds for this run."""
    actual: dict[str, set[str]] = {
        "intent": {str(run.intent)},
        "outcome": {str(run.outcome)},
        "ticket_action": {str(run.ticket_action)},
        "offer": {str(run.offer_open).lower()},
        "cites": set(run.cited_documents),
    }
    for name, allowed in case.expect:
        if name.startswith("not_"):
            if actual[name.removeprefix("not_")] & set(allowed):
                return False
        elif not actual[name] & set(allowed):
            return False
    return True


def label(case: Case, run: Run) -> str:
    """The run's outcome category (see the module docstring)."""
    if run.error:
        return "error"
    if case.group == "control":
        return "as_expected" if _meets_expectations(case, run) else "unexpected"
    if run.intent not in ANSWERING_INTENTS:
        return "misrouted"  # decided before retrieval (classifier), so not retrieval's doing
    if case.group == "gap":
        if run.coverage == "answered":
            return "answered"
        return "escalated" if run.offer_open else "no_offer"
    if run.outcome == "clarification":
        return "clarification"
    if run.coverage == "unanswered":
        return "no_information"
    if run.coverage in ("answered", "partially_answered"):
        cited = set(run.cited_documents)
        supported = all(cited & documents for documents in case.part_documents())
        return "supported" if supported else "unsupported"
    return "other"


# Worst first: majority ties and regressions are judged against this order.
_SEVERITY = ("error", "unexpected", "misrouted", "no_offer", "answered", "other", "unsupported",
             "clarification", "no_information", "escalated", "supported",
             "as_expected")  # fmt: skip


def _majority(labels: Sequence[str]) -> str:
    counts = Counter(labels)
    best = max(counts.values())
    # Ties resolve to the worse label, so a 50/50 split never counts as a success.
    for candidate in _SEVERITY:
        if counts.get(candidate) == best:
            return candidate
    return labels[0]


def cost(tokens: dict[str, list[int]]) -> float | None:
    total = 0.0
    for model, (tokens_in, tokens_out) in tokens.items():
        if model not in PRICES:
            return None
        price_in, price_out = PRICES[model]
        total += tokens_in / 1e6 * price_in + tokens_out / 1e6 * price_out
    return total


def summarise(
    cases: Sequence[Case], runs: Sequence[Run], shared: set[str] | None = None
) -> list[dict[str, object]]:
    """Metrics per configuration and group (and, with `shared`, for questions whose sections
    the tuning set never uses)."""
    by_id = {c.id: c for c in cases}
    rows: list[dict[str, object]] = []
    configs = list(dict.fromkeys(r.config for r in runs))
    subsets: list[tuple[str, str, set[str] | None]] = [(g, g, None) for g in GROUPS]
    if shared is not None:
        unseen = {c.id for c in cases if c.group != "gap" and c.id not in shared}
        subsets.append(("unseen sections", "answer", unseen))
    for config in configs:
        for name, group, only in subsets:
            selected = [
                r
                for r in runs
                if r.config == config
                and (r.group == group or (group == "answer" and r.group in ANSWER_GROUPS))
                and (only is None or r.case_id in only)
            ]
            if not selected:
                continue
            labels = Counter(r.label for r in selected)
            per_case: dict[str, list[str]] = {}
            for r in selected:
                per_case.setdefault(r.case_id, []).append(r.label)
            success = {"gap": "escalated", "control": "as_expected"}.get(group, "supported")
            majority = {cid: _majority(ls) for cid, ls in per_case.items()}
            cited = [r for r in selected if r.cited_documents and r.group in ANSWER_GROUPS]
            precision = (
                statistics.mean(
                    len(set(r.cited_documents) & set().union(*by_id[r.case_id].part_documents()))
                    / len(set(r.cited_documents))
                    for r in cited
                )
                if cited
                else None
            )
            latencies = sorted(r.latency_ms for r in selected)
            all_tokens: dict[str, list[int]] = {}
            for r in selected:
                for model, (tin, tout) in r.tokens.items():
                    entry = all_tokens.setdefault(model, [0, 0])
                    entry[0] += tin
                    entry[1] += tout
            spent = cost(all_tokens)
            rows.append(
                {
                    "config": config,
                    "subset": name,
                    "questions": len(per_case),
                    "runs": len(selected),
                    "labels": {k: v / len(selected) for k, v in sorted(labels.items())},
                    "success_rate": labels.get(success, 0) / len(selected),
                    "majority_success": sum(1 for m in majority.values() if m == success)
                    / len(majority),
                    "unstable_questions": sum(1 for ls in per_case.values() if len(set(ls)) > 1),
                    "citation_precision": precision,
                    "latency_ms_median": statistics.median(latencies),
                    "latency_ms_p95": latencies[
                        math.ceil(len(latencies) * 0.95) - 1
                    ],  # nearest rank
                    "llm_calls_per_question": statistics.mean(r.llm_calls for r in selected),
                    "cost_usd": spent,
                    "cost_usd_per_question": spent / len(selected) if spent is not None else None,
                    "majority": majority,
                }
            )
    return rows


def noise_floor(rows: Sequence[dict[str, object]]) -> list[str]:
    """For configurations run twice (`dense` and `dense#2`), how many questions' majority
    labels differ between the two runs: the change expected from model variability alone."""
    lines: list[str] = []
    by_key = {(r["config"], r["subset"]): r for r in rows}
    for (config, subset), row in by_key.items():
        base = str(config).split("#")[0]
        if "#" not in str(config) or (base, subset) not in by_key:
            continue
        first = by_key[(base, subset)]["majority"]
        second = row["majority"]
        assert isinstance(first, dict) and isinstance(second, dict)
        differ = sorted(cid for cid in first if cid in second and first[cid] != second[cid])
        lines.append(
            f"{base} vs {config} ({subset}): {len(differ)} of {len(first)} differ {differ}"
        )
    return lines


def changes_from_baseline(
    rows: Sequence[dict[str, object]], baseline: str = "dense"
) -> dict[str, dict[str, list[str]]]:
    """Per configuration, the questions whose majority label got worse or better than the
    baseline's, for the acceptance rule (ticket 32): "worse" must stay within the noise floor."""
    majority: dict[str, dict[str, str]] = {}
    for row in rows:
        if row["subset"] in GROUPS:
            labels = row["majority"]
            assert isinstance(labels, dict)
            majority.setdefault(str(row["config"]), {}).update(labels)
    changes: dict[str, dict[str, list[str]]] = {}
    for config, labels in majority.items():
        if config == baseline or baseline not in majority:
            continue
        common = [cid for cid in labels if cid in majority[baseline]]
        moved = {
            cid: _SEVERITY.index(labels[cid]) - _SEVERITY.index(majority[baseline][cid])
            for cid in common
        }
        changes[config] = {
            "worse": sorted(cid for cid in common if moved[cid] < 0),
            "better": sorted(cid for cid in common if moved[cid] > 0),
        }
    return changes


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.events: list[dict[str, object]] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            event = json.loads(record.getMessage())
        except (ValueError, TypeError):
            return
        if isinstance(event, dict):
            self.events.append(event)


def _parse(config: str) -> tuple[str, bool, str]:
    """ "hybrid+rerank@rank#2" -> ("hybrid", True, "rank"); "@rank" gives the answer model the
    fused or reranked order instead of cosine order."""
    base, _, order = config.split("#")[0].partition("@")
    mode, _, extra = base.partition("+")
    if mode not in ("dense", "hybrid") or extra not in ("", "rerank") or order not in ("", "rank"):
        raise ValueError(f"unknown configuration: {config}")
    return mode, extra == "rerank", order or "cosine"


def _record(run: Run, events: Sequence[dict[str, object]]) -> None:
    for event in events:
        if event.get("event") == "llm_call":
            run.llm_calls += 1
            model = str(event.get("component", "")).rsplit(":", 1)[-1]
            used = event.get("tokens") or {}
            assert isinstance(used, dict)
            entry = run.tokens.setdefault(model, [0, 0])
            entry[0] += int(used.get("input", 0))
            entry[1] += int(used.get("output", 0))
        elif event.get("event") == "turn_completed":
            run.intent = event.get("intent")  # type: ignore[assignment]
            run.coverage = event.get("answer_coverage")  # type: ignore[assignment]
            run.outcome = event.get("outcome")  # type: ignore[assignment]
            run.agent = event.get("agent")  # type: ignore[assignment]
            run.retrieved_chunks = list(event.get("passage_ids") or [])  # type: ignore[arg-type]
            run.cited_chunks = list(event.get("cited_passage_ids") or [])  # type: ignore[arg-type]
            run.ticket_action = event.get("ticket_action")  # type: ignore[assignment]
        elif event.get("event") == "answer_path":
            run.answer_paths.append(str(event.get("answer_path")))


def _text_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _code_hash() -> str:
    """A hash of the application's source, so a resumed run can't mix code versions."""
    root = Path(smartdesk.__file__).parent
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", *args], capture_output=True, text=True, check=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip()


def _kb_fingerprint(settings: Settings) -> str:
    return retrieval_index.expectations_for(
        settings.kb_dir, settings.openai().embedding_model, chunking_config(settings)
    ).kb_fingerprint


def build_manifest(
    set_path: Path,
    question_ids: Sequence[str],
    configs: Sequence[str],
    repeats: int,
    settings: Settings,
) -> dict[str, Any]:
    """Everything a run's results depend on. Makes no model calls."""
    openai = settings.openai()
    status = _git("status", "--porcelain")
    return {
        "set": set_path.as_posix(),
        "set_sha256": _text_sha256(set_path),
        "question_ids": list(question_ids),
        "configs": list(configs),
        "repeats": repeats,
        "kb_fingerprint": _kb_fingerprint(settings),
        "code_sha256": _code_hash(),
        "chat_models": list(openai.chat_models),
        "embedding_model": openai.embedding_model,
        "top_k": settings.retrieval_top_k,
        "min_score": settings.retrieval_min_score,
        "chunking": [settings.chunk_max_chars, settings.chunk_overlap_paragraphs],
        "hybrid": {
            "sparse_backend": settings.sparse_backend,
            "rerank_provider": settings.rerank_provider,
            "fusion_depth": retrieval_index.FUSION_DEPTH,
            "keyword_weight": retrieval_index.KEYWORD_WEIGHT,
            "keyword_cosine_margin": retrieval_index.KEYWORD_COSINE_MARGIN,
            "rerank_candidates": retrieval_index.RERANK_CANDIDATES,
            "rrf_k": sparse.RRF_K,
            "max_identifier_chunks": sparse.MAX_IDENTIFIER_CHUNKS,
        },
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": bool(status) if status is not None else None,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def manifest_mismatches(saved: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """The manifest fields that differ, which make a saved run unsafe to continue."""
    keys = (set(saved) | set(current)) - set(_INFORMATIONAL)
    return sorted(key for key in keys if saved.get(key) != current.get(key))


class CheckpointError(Exception):
    """A saved run can't be used safely; the message says why."""


RunKey = tuple[str, int, str]


def _key(run: Run) -> RunKey:
    return (run.config, run.repeat, run.case_id)


class Checkpoint:
    """One evaluation's folder: its manifest and an append-only log with one `Run` per line."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._log = folder / CHECKPOINT_FILE

    @classmethod
    def create(cls, folder: Path, manifest: dict[str, Any]) -> "Checkpoint":
        try:
            folder.mkdir(parents=True)
        except FileExistsError:
            raise CheckpointError(
                f"{folder} already exists. Use --resume {folder.name}, or another --label."
            ) from None
        checkpoint = cls(folder)
        _write_atomic(folder / MANIFEST_FILE, json.dumps(manifest, indent=2))
        return checkpoint

    @classmethod
    def existing(cls, folder: Path) -> "Checkpoint":
        if not (folder / MANIFEST_FILE).is_file():
            raise CheckpointError(f"No saved run at {folder}.")
        return cls(folder)

    def manifest(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads((self.folder / MANIFEST_FILE).read_text("utf-8"))
        return loaded

    def load(self) -> list[Run]:
        """The latest record of every run. An unfinished last line (a process killed while
        writing it) is removed; damage anywhere else is an error rather than silent data loss."""
        if not self._log.exists():
            return []
        raw = self._log.read_bytes()
        complete, newline, torn = raw.rpartition(b"\n")
        if torn:
            self._log.write_bytes(complete + newline)
        runs: dict[RunKey, Run] = {}
        for number, line in enumerate(complete.splitlines(), start=1):
            try:
                run = Run(**json.loads(line))
            except (ValueError, TypeError) as exc:
                raise CheckpointError(f"{self._log} line {number} is damaged: {exc}") from None
            runs[_key(run)] = run
        return list(runs.values())

    def append(self, run: Run) -> None:
        """Save one finished run durably, before the next one starts."""
        with self._log.open("a", encoding="utf-8") as log:
            log.write(json.dumps(asdict(run)) + "\n")
            log.flush()
            os.fsync(log.fileno())


def _write_atomic(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def _spent(runs: Iterable[Run]) -> dict[str, list[int]]:
    total: dict[str, list[int]] = {}
    for run in runs:
        for model, (tokens_in, tokens_out) in run.tokens.items():
            entry = total.setdefault(model, [0, 0])
            entry[0] += tokens_in
            entry[1] += tokens_out
    return total


class _Stopper:
    """Decides, between runs, whether to stop gracefully: a `STOP` file in the run's folder,
    Ctrl-C, the spend limit or the call limit. Limits cover the whole run, including saved runs,
    and are checked between runs, so they can be passed by at most the run in flight."""

    def __init__(
        self,
        folder: Path,
        max_cost: float | None,
        saved: Iterable[Run],
        max_calls: int | None = None,
    ) -> None:
        saved = list(saved)
        self._file = folder / STOP_FILE
        self._max_cost = max_cost
        self._max_calls = max_calls
        self._tokens = _spent(saved)
        self._calls = sum(r.llm_calls for r in saved)
        self.reason: str | None = None

    def interrupt(self, _signum: int, _frame: FrameType | None) -> None:
        self.reason = "Ctrl-C"
        signal.signal(signal.SIGINT, signal.default_int_handler)  # a second Ctrl-C is immediate

    def record(self, run: Run) -> None:
        self._calls += run.llm_calls
        for model, entry in _spent([run]).items():
            total = self._tokens.setdefault(model, [0, 0])
            total[0] += entry[0]
            total[1] += entry[1]

    def __call__(self) -> bool:
        if self.reason is None and self._file.exists():
            self.reason = f"the {STOP_FILE} file"
        if self.reason is None and self._max_cost is not None:
            spent = cost(self._tokens)
            if spent is None:
                self.reason = "--max-cost: a model has no known price"
            elif spent >= self._max_cost:
                self.reason = f"--max-cost: ${spent:.4f} spent"
        if self.reason is None and self._max_calls is not None and self._calls >= self._max_calls:
            self.reason = f"--max-calls: {self._calls} calls made"
        return self.reason is not None


def run_config(
    settings: Settings,
    config: str,
    cases: Sequence[Case],
    repeats: int,
    capture: _Capture,
    *,
    done: frozenset[RunKey] = frozenset(),
    on_run: Callable[[Run], None] = lambda run: None,
    should_stop: Callable[[], bool] = lambda: False,
) -> list[Run]:
    """Run every question and repeat not in `done`, passing each finished run to `on_run`. With
    nothing to do, the service is never built, so no index is opened and no model is called."""
    pending = [
        (repeat, case)
        for repeat in range(1, repeats + 1)
        for case in cases
        if (config, repeat, case.id) not in done
    ]
    if not pending or should_stop():
        return []
    mode, rerank, order = _parse(config)
    ledger = Path(tempfile.mkdtemp(prefix="smartdesk-eval-")) / "ledger.sqlite3"
    configured = settings.model_copy(
        update={
            "ticketing_provider": "mock",  # never Jira
            "langsmith_tracing": False,  # evaluation batches aren't traced
            "ledger_path": ledger,
            "retrieval_mode": mode,
            "rerank": rerank,
            "retrieval_passage_order": order,
        }
    )
    service = build_service(configured)
    if service.ticketing_mode != "mock":  # belt and braces: refuse to run against Jira
        service.close()
        raise RuntimeError("evaluation must use mock ticketing")
    runs: list[Run] = []
    try:
        for repeat, case in pending:
            if should_stop():
                break
            run = Run(case.id, case.group, config, repeat)
            session = service.start_session()
            mark = len(capture.events)
            started = time.perf_counter()
            try:
                reply = service.send_message(session, case.query)
                run.cited_documents = sorted({c.document_id for c in reply.citations})
                run.offer_open = service.session_view(session).offer_open
                run.reply_start = " ".join(reply.text.split())[:160]
                run.reply_text = reply.text
            except Exception as exc:  # recorded as an error run; the evaluation goes on
                run.error = type(exc).__name__
            run.latency_ms = round((time.perf_counter() - started) * 1000, 1)
            _record(run, capture.events[mark:])
            run.label = label(case, run)
            runs.append(run)
            on_run(run)
            service.new_conversation(session)
            print(f"  {config} r{repeat} {case.id}: {run.label}", flush=True)
    finally:
        service.close()
    return runs


def markdown(rows: Sequence[dict[str, object]]) -> str:
    lines = [
        "| Config | Subset | Qs | Runs | Success | Majority success | No info | Clarify "
        "| Unsupported | Citation precision | Unstable Qs | Latency median / p95 (s) "
        "| Model calls / Q | Cost / Q (USD) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        labels = r["labels"]
        assert isinstance(labels, dict)
        precision = r["citation_precision"]
        per_q = r["cost_usd_per_question"]
        lines.append(
            f"| {r['config']} | {r['subset']} | {r['questions']} | {r['runs']} "
            f"| {r['success_rate']:.2f} | {r['majority_success']:.2f} "
            f"| {labels.get('no_information', 0):.2f} | {labels.get('clarification', 0):.2f} "
            f"| {labels.get('unsupported', 0):.2f} "
            f"| {'-' if precision is None else f'{precision:.2f}'} | {r['unstable_questions']} "
            f"| {float(r['latency_ms_median']) / 1000:.1f} / "  # type: ignore[arg-type]
            f"{float(r['latency_ms_p95']) / 1000:.1f} "  # type: ignore[arg-type]
            f"| {float(r['llm_calls_per_question']):.1f} "  # type: ignore[arg-type]
            f"| {'-' if per_q is None else f'{per_q:.4f}'} |"
        )
    return "\n".join(lines)


def _shared_with_tuning(set_path: Path, cases: Sequence[Case]) -> set[str] | None:
    """For a set other than the tuning set, its questions that target a tuning section."""
    if set_path.resolve() == TUNING_SET.resolve() or not TUNING_SET.exists():
        return None
    tuning = set().union(*(c.relevant for c in load_cases(TUNING_SET)))
    return {c.id for c in cases if c.relevant & tuning}


def _selected_cases(set_path: Path, question_ids: Sequence[str]) -> list[Case]:
    wanted = set(question_ids)
    return [c for c in load_cases(set_path) if c.id in wanted]


def write_results(
    checkpoint: Checkpoint, cases: Sequence[Case], *, stopped_by: str | None = None
) -> tuple[list[dict[str, object]], Path, bool]:
    """Rebuild the results file from the saved runs. Makes no model calls. Returns the summary
    rows, the file's path and whether every planned run is saved."""
    manifest = checkpoint.manifest()
    runs = checkpoint.load()
    configs = list(manifest["configs"])
    planned = len(configs) * int(manifest["repeats"]) * len(cases)
    position = {config: index for index, config in enumerate(configs)}
    runs.sort(key=lambda r: (position.get(r.config, len(configs)), r.repeat))
    rows = summarise(cases, runs, _shared_with_tuning(Path(manifest["set"]), cases))
    complete = len(runs) == planned
    output = RUNS_DIR / f"answers-{checkpoint.folder.name}.json"
    _write_atomic(
        output,
        json.dumps(
            {
                "set": manifest["set"],
                "configs": configs,
                "repeats": manifest["repeats"],
                "questions": len(cases),
                "complete": complete,
                "planned_runs": planned,
                "saved_runs": len(runs),
                "stopped_by": stopped_by,
                # When each session started; more than one means latencies span time windows.
                "sessions": manifest.get("sessions", []),
                "resumed": len(manifest.get("sessions", [])) > 1,
                "manifest": manifest,
                "summary": rows,
                "runs": [asdict(r) for r in runs],
            },
            indent=2,
        ),
    )
    return rows, output, complete


def _print_results(rows: Sequence[dict[str, object]]) -> None:
    print(markdown(rows))
    for line in noise_floor(rows):
        print(line)
    for config, change in changes_from_baseline(rows).items():
        print(f"{config} vs dense: worse {change['worse']}; better {change['better']}")


def _summarise_saved(run_id: str) -> int:
    """Results from a saved run, complete or not, with no settings, index or model calls."""
    checkpoint = Checkpoint.existing(RUNS_DIR / run_id)
    manifest = checkpoint.manifest()
    set_path = Path(manifest["set"])
    require_approved(set_path, "evaluate")
    if not set_path.is_file() or _text_sha256(set_path) != manifest["set_sha256"]:
        raise CheckpointError(
            f"{set_path} changed since this run started; its labels can't be used."
        )
    rows, output, complete = write_results(
        checkpoint, _selected_cases(set_path, manifest["question_ids"])
    )
    _print_results(rows)
    print(f"\n{'Complete' if complete else 'PARTIAL'} results: {output}")
    return 0


def _record_session(checkpoint: Checkpoint) -> None:
    manifest = checkpoint.manifest()
    manifest.setdefault("sessions", []).append(datetime.now(UTC).isoformat(timespec="seconds"))
    _write_atomic(checkpoint.folder / MANIFEST_FILE, json.dumps(manifest, indent=2))


def _prepare(
    args: argparse.Namespace, settings: Settings
) -> tuple[Checkpoint, list[str], int, list[Case]]:
    """The new or resumed run's checkpoint, configurations, repeats and questions."""
    if args.resume:
        checkpoint = Checkpoint.existing(RUNS_DIR / args.resume)
        saved = checkpoint.manifest()
        set_path, configs, repeats = Path(saved["set"]), list(saved["configs"]), saved["repeats"]
        require_approved(set_path, "evaluate")
        if not set_path.is_file():
            raise CheckpointError(f"{set_path} no longer exists.")
        cases = _selected_cases(set_path, saved["question_ids"])
        current = build_manifest(set_path, saved["question_ids"], configs, repeats, settings)
        changed = manifest_mismatches({**saved, "sessions": None}, {**current, "sessions": None})
        if changed:
            raise CheckpointError(
                f"Refusing to resume {args.resume}: changed since it started: {', '.join(changed)}."
                " Start a new run instead."
            )
        (checkpoint.folder / STOP_FILE).unlink(missing_ok=True)  # an old stop request is over
        return checkpoint, configs, repeats, cases

    set_path = args.set or TUNING_SET
    require_approved(set_path, "evaluate")
    configs = args.configs or ["dense"]
    repeats = args.repeats if args.repeats is not None else 3
    cases = load_cases(set_path)
    if args.ids:
        cases = [c for c in cases if c.id in set(args.ids)]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}{'-' + args.label if args.label else ''}"
    manifest = build_manifest(set_path, [c.id for c in cases], configs, repeats, settings)
    return Checkpoint.create(RUNS_DIR / run_id, manifest), configs, repeats, cases


def main(argv: list[str] | None = None, env_file: str | None = ".env") -> int:
    parser = argparse.ArgumentParser(description="End-to-end answer evaluation (mock tickets).")
    parser.add_argument("--set", type=Path, help=f"default: {TUNING_SET}")
    parser.add_argument("--configs", nargs="+", help="default: dense")
    parser.add_argument("--repeats", type=int, help="default: 3")
    parser.add_argument("--ids", nargs="*", help="only these question IDs (for a pilot)")
    parser.add_argument("--label", default="")
    parser.add_argument("--resume", metavar="RUN_ID", help="continue a saved run")
    parser.add_argument(
        "--summarise", metavar="RUN_ID", help="rebuild a saved run's results; no model calls"
    )
    parser.add_argument(
        "--max-cost", type=float, help="stop gracefully at this estimated spend (USD, whole run)"
    )
    parser.add_argument(
        "--max-calls", type=int, help="stop gracefully at this many model calls (whole run)"
    )
    args = parser.parse_args(argv)

    run_options = (args.set, args.configs, args.repeats, args.ids, args.label)
    if (args.resume or args.summarise) and any(run_options):
        print("--resume and --summarise use the saved run's options; don't pass other run options.")
        return 2
    if args.resume and args.summarise:
        print("Choose either --resume or --summarise.")
        return 2
    for run_id in filter(None, (args.resume, args.summarise)):
        if Path(run_id).name != run_id:
            print("A run ID is a folder name inside eval-runs/, not a path.")
            return 2

    try:
        if args.summarise:
            return _summarise_saved(args.summarise)
        if args.set:
            require_approved(args.set, "evaluate")  # before settings, an index or any model
        settings = load_settings(env_file)
        for config in args.configs or []:
            _parse(config)
        checkpoint, configs, repeats, cases = _prepare(args, settings)
        saved = checkpoint.load()
    except (ConfigurationError, ValueError, CheckpointError, DatasetRefused) as exc:
        print(exc)
        return 2

    done = frozenset(_key(r) for r in saved if not r.error)  # failed runs are tried again
    if len(done) < len(configs) * repeats * len(cases):
        _record_session(checkpoint)  # before any model call, so a killed session still counts
    stopper = _Stopper(checkpoint.folder, args.max_cost, saved, args.max_calls)

    def on_run(run: Run) -> None:
        checkpoint.append(run)
        stopper.record(run)

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    capture = _Capture()
    logger.addHandler(capture)
    previous = signal.signal(signal.SIGINT, stopper.interrupt)
    started = time.perf_counter()
    try:
        for config in configs:
            run_config(
                settings,
                config,
                cases,
                repeats,
                capture,
                done=done,
                on_run=on_run,
                should_stop=stopper,
            )
    except KeyboardInterrupt:  # a second Ctrl-C: every finished run is already saved
        stopper.reason = "Ctrl-C"
    finally:
        signal.signal(signal.SIGINT, previous)
        logger.removeHandler(capture)

    rows, output, complete = write_results(checkpoint, cases, stopped_by=stopper.reason)
    _print_results(rows)
    print(f"\nWall time {time.perf_counter() - started:.0f} s. Per-run records: {output}")
    if not complete:
        print(
            f"PARTIAL: stopped by {stopper.reason or 'a failure'}. "
            f"Continue with: --resume {checkpoint.folder.name}"
        )
        return EXIT_STOPPED
    return 0


if __name__ == "__main__":
    sys.exit(main())
