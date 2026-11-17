"""Compare retrieval modes on the labelled retrieval set (ticket 32; feeds tickets 21-22).

Usage:
    uv run python -m smartdesk.tools.eval_retrieval                    # dense only
    uv run python -m smartdesk.tools.eval_retrieval --modes dense hybrid hybrid+rerank

For every question in `evaluation/retrieval-set.yaml`, each mode retrieves the top k (the
configured `SMARTDESK_RETRIEVAL_TOP_K`) twice:
- **global**: no preference, the single answer path;
- **preferred**: preferring the Category of the expected Chunks, as a Specialist Agent does.

Reported per mode and question group: hit@1, hit@3 and hit@k (a relevant Chunk among the
first results), MRR@k, recall@k (the share of a question's relevant Chunks retrieved), and
"gate pass" (the best cosine score reaches
`SMARTDESK_RETRIEVAL_MIN_SCORE`, the confidence gate of ADR-0003). For the gap questions, a
lower gate pass is better. Latency is the search time per question. Query embeddings are made
once and shared by every mode (their latency is reported separately), so the modes are compared
on retrieval alone. Reranking adds model calls and is measured as part of its mode.

Uses real embedding API calls (a fraction of a cent) and, for the reranking modes, one
chat call per search (about 10 US cents per mode for the full set). Stop the
SmartDesk app first: the local index folder can only be open in one process. Per-question
results are written to `eval-runs/` (git-ignored); the summary is printed as Markdown.
"""

import argparse
import json
import math
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml

from smartdesk.app.factory import build_llm, chunking_config
from smartdesk.config import ConfigurationError, load_settings
from smartdesk.evaluation.guard import DatasetRefused, require_approved
from smartdesk.llm.provider import EmbeddingProvider, LLMProvider
from smartdesk.retrieval.index import (
    IndexUnavailableError,
    PassageOrder,
    Reranker,
    Retriever,
    expectations_for,
    open_index,
)
from smartdesk.retrieval.rerank import BGEReranker, LLMReranker
from smartdesk.retrieval.vector_store import ScoredChunk

DEFAULT_SET = Path("evaluation/retrieval-set.yaml")
RUNS_DIR = Path("eval-runs")
GROUPS = ("answerable", "exact_term", "gap")
IT_ONBOARDING = ("ON-02", "ON-04", "ON-05")  # the Onboarding documents in the IT Category


@dataclass(frozen=True)
class Question:
    group: str
    id: str
    query: str
    relevant: tuple[str, ...]

    @property
    def category(self) -> str | None:
        """The Category of the expected Chunks (IT-* and `IT_ONBOARDING` are IT; the rest HR)."""
        if not self.relevant:
            return None
        document = self.relevant[0].split("#")[0]
        return "IT" if document.startswith("IT-") or document in IT_ONBOARDING else "HR"


def load_questions(path: Path) -> list[Question]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [
        Question(group, item["id"], item["query"], tuple(item.get("relevant", ())))
        for group in GROUPS
        for item in data.get(group, [])
    ]


class CachedEmbedder:
    """Embeds each text once; every later call for the same text reuses the vector."""

    def __init__(self, inner: EmbeddingProvider) -> None:
        self._inner = inner
        self._vectors: dict[str, list[float]] = {}
        self.latencies_ms: list[float] = []

    def warm(self, texts: Sequence[str]) -> None:
        for text in dict.fromkeys(texts):
            started = time.perf_counter()
            self._vectors[text] = self._inner.embed([text])[0]
            self.latencies_ms.append((time.perf_counter() - started) * 1000)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        missing = [t for t in texts if t not in self._vectors]
        if missing:
            self.warm(missing)
        return [self._vectors[t] for t in texts]


Search = Callable[[str, Sequence[str] | None], list[ScoredChunk]]


def _rank(hits: Sequence[ScoredChunk], relevant: Sequence[str]) -> int | None:
    """1-based position of the first relevant Chunk, or None."""
    return next((i for i, h in enumerate(hits, 1) if h.chunk.chunk_id in relevant), None)


def evaluate(
    search: Search, questions: Sequence[Question], min_score: float
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for question in questions:
        for scope in ("global", "preferred"):
            prefer = [question.category] if scope == "preferred" and question.category else None
            if scope == "preferred" and prefer is None:
                continue  # gap questions have no expected Category
            started = time.perf_counter()
            # Scored by the selection ranking (fused or reranked order when there is one), not
            # the order passages are later shown to the answer model in.
            hits = sorted(search(question.query, prefer), key=lambda h: h.order, reverse=True)
            elapsed = (time.perf_counter() - started) * 1000
            best = max((h.score for h in hits), default=0.0)
            rows.append(
                {
                    "id": question.id,
                    "group": question.group,
                    "scope": scope,
                    "rank": _rank(hits, question.relevant),
                    "recall": (
                        len({h.chunk.chunk_id for h in hits} & set(question.relevant))
                        / len(question.relevant)
                        if question.relevant
                        else 0.0
                    ),
                    "best_cosine": round(best, 4),
                    "gate_pass": best >= min_score,
                    "latency_ms": round(elapsed, 2),
                    "top": [[h.chunk.chunk_id, round(h.score, 4)] for h in hits],
                }
            )
    return rows


def summarise(rows: Sequence[dict[str, object]], k: int) -> list[dict[str, object]]:
    summary: list[dict[str, object]] = []
    for group in GROUPS:
        for scope in ("global", "preferred"):
            selected = [r for r in rows if r["group"] == group and r["scope"] == scope]
            if not selected:
                continue
            ranks = [r["rank"] for r in selected]
            latencies = [float(r["latency_ms"]) for r in selected]  # type: ignore[arg-type]

            def hit(n: int, ranks: list[object] = ranks) -> float:
                return sum(1 for r in ranks if isinstance(r, int) and r <= n) / len(ranks)

            summary.append(
                {
                    "group": group,
                    "scope": scope,
                    "n": len(selected),
                    "hit@1": hit(1),
                    "hit@3": hit(3),
                    f"hit@{k}": hit(k),
                    f"mrr@{k}": sum(1 / r for r in ranks if isinstance(r, int)) / len(ranks),
                    f"recall@{k}": statistics.mean(float(r["recall"]) for r in selected),  # type: ignore[arg-type]
                    "gate_pass": sum(1 for r in selected if r["gate_pass"]) / len(selected),
                    "latency_ms_median": statistics.median(latencies),
                    "latency_ms_p95": sorted(latencies)[math.ceil(len(latencies) * 0.95) - 1],
                }
            )
    return summary


def markdown(results: dict[str, list[dict[str, object]]], k: int, embed_ms: float) -> str:
    lines = [
        f"| Mode | Group | Scope | n | hit@1 | hit@3 | hit@{k} | MRR@{k} | recall@{k} | gate pass "
        "| latency median (ms) | p95 (ms) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, summary in results.items():
        for s in summary:
            relevance = (
                ("-", "-", "-", "-", "-")
                if s["group"] == "gap"
                else (
                    f"{s['hit@1']:.2f}",
                    f"{s['hit@3']:.2f}",
                    f"{s[f'hit@{k}']:.2f}",
                    f"{s[f'mrr@{k}']:.3f}",
                    f"{s[f'recall@{k}']:.3f}",
                )
            )
            lines.append(
                f"| {mode} | {s['group']} | {s['scope']} | {s['n']} | "
                + " | ".join(relevance)
                + f" | {s['gate_pass']:.2f} | {s['latency_ms_median']:.1f} "
                f"| {s['latency_ms_p95']:.1f} |"
            )
    lines.append(f"\nQuery embedding (shared by all modes): median {embed_ms:.0f} ms per query.")
    return "\n".join(lines)


def searchers(
    retriever: Retriever,
    modes: Sequence[str],
    llm: LLMProvider,
    reranker: Reranker | None = None,
    passage_order: PassageOrder = "cosine",
) -> dict[str, Search]:
    reranker = reranker or LLMReranker(llm)
    hybrid = retriever.variant("hybrid", passage_order=passage_order)
    reranked = retriever.variant("hybrid", reranker, passage_order=passage_order)
    dense_reranked = retriever.variant("dense", reranker, passage_order=passage_order)
    available: dict[str, Search] = {
        "dense": lambda q, p: retriever.search(q, prefer=p),
        "hybrid": lambda q, p: hybrid.search(q, prefer=p),
        "hybrid+rerank": lambda q, p: reranked.search(q, prefer=p),
        "dense+rerank": lambda q, p: dense_reranked.search(q, prefer=p),
    }
    unknown = [m for m in modes if m not in available]
    if unknown:
        raise ValueError(f"unknown mode(s): {', '.join(unknown)}")
    return {m: available[m] for m in modes}


def main(argv: list[str] | None = None, env_file: str | None = ".env") -> int:
    parser = argparse.ArgumentParser(description="Compare SmartDesk retrieval modes.")
    parser.add_argument("--set", type=Path, default=DEFAULT_SET, help="labelled retrieval set")
    parser.add_argument("--modes", nargs="+", default=["dense"], help="modes to compare")
    parser.add_argument("--label", default="", help="a short name for this run's output file")
    args = parser.parse_args(argv)

    try:
        require_approved(args.set, "evaluate")  # before its questions are read
        settings = load_settings(env_file)
        llm = build_llm(settings)
        embedder = CachedEmbedder(llm)
        openai = settings.openai()
    except (ConfigurationError, DatasetRefused) as exc:
        print(exc)
        return 2

    questions = load_questions(args.set)
    expected = expectations_for(settings.kb_dir, openai.embedding_model, chunking_config(settings))
    try:
        retriever = open_index(
            settings.index_dir,
            embedder,
            expected,
            settings.retrieval_top_k,
            keyword_floor=settings.retrieval_min_score,
            sparse_backend=settings.sparse_backend,
            model_cache_dir=settings.model_cache_dir,
        )
    except IndexUnavailableError as exc:
        print(exc)
        return 1

    k = settings.retrieval_top_k
    with retriever:
        embedder.warm([q.query for q in questions])
        try:
            reranker = (
                BGEReranker(settings.model_cache_dir) if settings.rerank_provider == "bge" else None
            )
            modes = searchers(
                retriever, args.modes, llm, reranker, passage_order=settings.retrieval_passage_order
            )
        except ValueError as exc:
            print(exc)
            return 2
        runs = {
            mode: evaluate(search, questions, settings.retrieval_min_score)
            for mode, search in modes.items()
        }

    results = {mode: summarise(rows, k) for mode, rows in runs.items()}
    embed_ms = statistics.median(embedder.latencies_ms)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    RUNS_DIR.mkdir(exist_ok=True)
    output = RUNS_DIR / f"retrieval-{stamp}{'-' + args.label if args.label else ''}.json"
    output.write_text(
        json.dumps(
            {
                "set": str(args.set),
                "top_k": k,
                "min_score": settings.retrieval_min_score,
                "embedding_model": openai.embedding_model,
                "kb_fingerprint": expected.kb_fingerprint,
                "embedding_ms_median": embed_ms,
                "summary": results,
                "questions": runs,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(markdown(results, k, embed_ms))
    print(f"\nPer-question results: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
