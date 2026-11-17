"""Plan, and only with approval run, the GPT-4o judges on a saved evaluation run (D-22).

Usage:
    uv run python -m smartdesk.tools.eval_judges --results eval-runs/answers-<run>.json

That makes no model calls: it prints how many judge calls the run allows, which were skipped and
why, and an estimated cost. Paid execution needs a limit and `--confirm-calls`, which must repeat
the planned number of calls, so it can't happen without reading the plan first:

    --execute --total-cap <USD> --confirm-calls <N>    # application runs and judges together
    --execute --max-cost <USD> --confirm-calls <N>     # judges only

`--total-cap` covers the saved run's own recorded cost as well. Results go to
`eval-runs/judges-<run>.jsonl`. Running again skips what's already judged, and earlier spend counts
towards the limit, so repeating can't pass it. Only pinned, approved datasets are accepted
(`evaluation/approved-datasets.yaml`), and paid calls need the dataset's "judge" approval; the
held-out set is never read. Judge calls are never traced.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from langsmith import tracing_context

from smartdesk.app.factory import build_openai_client
from smartdesk.config import ConfigurationError, load_settings
from smartdesk.evaluation.guard import DatasetRefused, reference_file, require_approved
from smartdesk.evaluation.judges import (
    JUDGE_MODEL,
    JUDGES,
    JudgeResult,
    application_spend,
    estimate_cost,
    load_reference_version,
    load_references,
    plan_judging,
    run_judges,
    unapproved_references,
)
from smartdesk.evaluation.scoring import load_results
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.retrieval.index import expectations_for, load_chunks
from smartdesk.tools.eval_answers import PRICES, load_cases

DOCS = Path("knowledge-base/documents")
RUNS_DIR = Path("eval-runs")


def _earlier_results(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main(argv: Sequence[str] | None = None, env_file: str | None = ".env") -> int:
    parser = argparse.ArgumentParser(description="Plan or run the model judges on a saved run.")
    parser.add_argument("--results", type=Path, required=True, help="an eval_answers results file")
    parser.add_argument("--judges", nargs="+", choices=JUDGES, default=list(JUDGES))
    parser.add_argument("--model", default=JUDGE_MODEL, choices=sorted(PRICES))
    parser.add_argument("--execute", action="store_true", help="make the paid calls")
    limit = parser.add_mutually_exclusive_group()
    limit.add_argument("--max-cost", type=float, help="limit for judge calls alone (USD)")
    limit.add_argument("--total-cap", type=float, help="limit for this run and its judges (USD)")
    parser.add_argument("--confirm-calls", type=int, help="required with --execute: planned calls")
    args = parser.parse_args(argv)

    try:
        saved = load_results(args.results)
        require_approved(saved.set_path, "evaluate")  # before its questions are read
        reference_path = reference_file(saved.set_path)  # the dataset's own, if pinned
        wanted = {r.case_id for r in saved.runs}
        cases = [c for c in load_cases(saved.set_path) if c.id in wanted]
        _, chunks = load_chunks(DOCS, ChunkingConfig())
        fingerprint = expectations_for(DOCS, "unused", ChunkingConfig()).kb_fingerprint
        plan = plan_judging(
            cases,
            saved.runs,
            references := load_references(reference_path),
            {c.chunk_id: c.text for c in chunks},
            kb_matches=saved.kb_fingerprint == fingerprint,
            judges=args.judges,
            model=args.model,
        )
    except (DatasetRefused, ValueError, OSError, KeyError) as exc:
        print(f"Refused: {exc}")
        return 2

    output = RUNS_DIR / f"judges-{args.results.stem.removeprefix('answers-')}.jsonl"
    earlier = _earlier_results(output)
    done = {(r["judge"], r["config"], r["case_id"], r["repeat"]) for r in earlier if not r["error"]}
    tasks = [task for task in plan.tasks if task.key not in done]
    earlier_spend = sum(r["cost_usd"] for r in earlier)
    try:
        application = application_spend(saved.runs)
    except ValueError as exc:
        if args.total_cap is not None:
            print(f"Refused: {exc} A total cap needs every price.")
            return 2
        application = None

    print(f"Planned judge calls: {len(tasks)}, with {args.model}")
    print(f"Reference facts: {reference_path.name} v{load_reference_version(reference_path)}")
    print(f"Estimated cost of these calls: ${estimate_cost(tasks, args.model):.4f}")
    if application is not None:
        print(f"Application runs already cost: ${application:.4f}")
    if earlier:
        print(f"Earlier judge calls: {len(earlier)}, ${earlier_spend:.4f}")
    for reason, count in sorted(plan.skipped.items()):
        print(f"Skipped {count}: {reason}")
    if not args.execute:
        print("No model calls were made.")
        return 0
    try:
        require_approved(saved.set_path, "judge")
    except DatasetRefused as exc:
        print(f"Not run: {exc}")
        return 2
    draft = unapproved_references({task.case_id for task in tasks}, references)
    if draft:
        print(f"Not run: {len(draft)} questions have reference facts the Owner hasn't approved.")
        return 2
    if args.confirm_calls != len(tasks) or (args.max_cost is None and args.total_cap is None):
        print("Not run: --execute needs a limit and --confirm-calls with the planned number.")
        return 2
    if args.total_cap is not None:
        assert application is not None
        judge_limit = args.total_cap - application - earlier_spend
    else:
        assert args.max_cost is not None
        judge_limit = args.max_cost - earlier_spend
    if judge_limit <= 0:
        print("Not run: the limit is already used up.")
        return 3
    print(f"Limit for these judge calls: ${judge_limit:.4f}")

    try:
        settings = load_settings(env_file)
        client = build_openai_client(settings.openai().api_key, settings.openai().timeout_seconds)
    except ConfigurationError as exc:
        print(exc)
        return 2

    with output.open("a", encoding="utf-8") as log:

        def on_result(result: JudgeResult) -> None:
            log.write(json.dumps(asdict(result)) + "\n")
            log.flush()

        with tracing_context(enabled=False):
            results, spent, finished = run_judges(
                tasks,
                client,
                max_cost=judge_limit,
                model=args.model,
                on_result=on_result,
                largest_earlier_call=max((r["cost_usd"] for r in earlier), default=0.0),
            )
    print(f"{len(results)} calls, ${spent:.4f} spent, written to {output}")
    if not finished:
        print("PARTIAL: stopped before the next call could pass --max-cost.")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
