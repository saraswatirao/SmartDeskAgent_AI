"""Check LangSmith tracing with one real question, and print the trace it produced.

    uv run python -m smartdesk.tools.trace_check

Sends one fictional question through the full Application Service with the real model and index.
**Ticketing is always the in-memory mock and the ledger is temporary, so it never touches Jira.**
It then reads the trace back from LangSmith, prints its steps and checks that the question's text
wasn't uploaded. Uses one question's worth of model calls (about 4; a fraction of a cent).
"""

import argparse
import json
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from smartdesk.app.factory import build_service
from smartdesk.config import ConfigurationError, load_settings
from smartdesk.observability import tracing

DEFAULT_QUESTION = "How do I reset my password?"
READ_BACK_ATTEMPTS = 10
READ_BACK_WAIT_SECONDS = 3.0


def _print_tree(runs: Sequence[Any], parent: Any, depth: int = 0) -> None:
    for run in sorted(
        (r for r in runs if r.parent_run_id == parent), key=lambda r: str(r.start_time)
    ):
        print(f"{'  ' * depth}- {run.name} ({run.run_type})")
        _print_tree(runs, run.id, depth + 1)


def _read_back(root_id: Any) -> list[Any]:
    client = tracing.client()
    assert client is not None
    runs: list[Any] = []
    for _ in range(READ_BACK_ATTEMPTS):
        time.sleep(READ_BACK_WAIT_SECONDS)
        runs = list(client.list_runs(project_name=tracing.project(), trace_id=root_id))
        if len(runs) > 1 and all(r.end_time for r in runs):
            return runs
    return runs


def main(argv: list[str] | None = None, env_file: str | None = ".env") -> int:
    parser = argparse.ArgumentParser(description="Check LangSmith tracing with one question.")
    parser.add_argument("--question", default=DEFAULT_QUESTION)
    args = parser.parse_args(argv)
    try:
        settings = load_settings(env_file).model_copy(
            update={
                "ticketing_provider": "mock",  # never Jira
                "ledger_path": Path(tempfile.mkdtemp(prefix="smartdesk-trace-")) / "ledger.sqlite3",
            }
        )
    except ConfigurationError as exc:
        print(exc)
        return 2
    if not settings.langsmith_tracing or settings.langsmith_api_key is None:
        print("Tracing is off. In .env, set LANGSMITH_TRACING=true and LANGSMITH_API_KEY.")
        return 2

    service = build_service(settings)
    if service.ticketing_mode != "mock":  # belt and braces
        service.close()
        raise RuntimeError("the trace check must use mock ticketing")
    try:
        started = time.time()
        reply = service.send_message(service.start_session(), args.question)
        print(f"Reply received ({len(reply.citations)} citation(s)).")
        tracing.flush()
        client = tracing.client()
        assert client is not None
        time.sleep(READ_BACK_WAIT_SECONDS)
        roots = [
            r
            for r in client.list_runs(project_name=tracing.project(), is_root=True, limit=10)
            if r.name == "smartdesk_turn" and r.start_time.timestamp() >= started - 120
        ]
        if not roots:
            print(f"No trace found yet in project '{tracing.project()}'. Check the dashboard.")
            return 1
        root = roots[0]
        runs = _read_back(root.id)
    finally:
        service.close()

    print(f"\nProject: {tracing.project()}\nTrace: {client.get_run_url(run=root)}\n")
    print(f"- {root.name} ({root.run_type})")
    _print_tree(runs, root.id, 1)

    uploaded = json.dumps(
        [{"i": r.inputs, "o": r.outputs, "e": r.extra, "x": r.error} for r in runs], default=str
    )
    if args.question.lower() in uploaded.lower():
        print("\nFAILED: the question's text was uploaded.")
        return 1
    print(f"\nOK: {len(runs)} steps traced; the question's text is not in the trace.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
