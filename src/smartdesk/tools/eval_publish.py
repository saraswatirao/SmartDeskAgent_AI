"""Score a saved evaluation run and prepare it for LangSmith (D-22). Offline by default.

Usage:
    uv run python -m smartdesk.tools.eval_publish --results eval-runs/answers-<run>.json

That makes no network calls. It prints the deterministic scores and writes the exact upload to
`eval-runs/publish-<label>/` for inspection. To upload, add both of these; the second must repeat
the dataset name printed by the offline run:

    --upload --confirm-dataset <dataset-name>

Only pinned, approved datasets are accepted (`evaluation/approved-datasets.yaml`), and an upload
needs the dataset's "publish" approval; the held-out set is never read. Uploads go to
`smartdesk-eval-*` datasets and experiments, separate from the application's trace project.
"""

import argparse
import json
import sys
from pathlib import Path

from langsmith import Client, tracing_context

from smartdesk.config import ConfigurationError, load_settings
from smartdesk.evaluation.guard import DatasetRefused, reference_file, require_approved
from smartdesk.evaluation.judges import (
    load_reference_version,
    load_references,
    unapproved_references,
)
from smartdesk.evaluation.publish import (
    Bundle,
    NotSyntheticError,
    build_bundle,
    bundle_counts,
    default_label,
    publish_bundle,
)
from smartdesk.evaluation.scoring import load_results, markdown_summary, summarise_scores
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.retrieval.index import expectations_for
from smartdesk.tools.eval_answers import load_cases

DOCS = Path("knowledge-base/documents")
RUNS_DIR = Path("eval-runs")


def _load_judge_scores(path: Path | None) -> dict[tuple[str, str, str, int], float]:
    if path is None:
        return {}
    scores: dict[tuple[str, str, str, int], float] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        result = json.loads(line)
        if result["score"] is not None:
            key = (result["judge"], result["config"], result["case_id"], result["repeat"])
            scores[key] = result["score"]
    return scores


def _upload(bundle: Bundle, env_file: str | None) -> dict[str, int]:
    settings = load_settings(env_file)
    if settings.langsmith_api_key is None:
        raise ConfigurationError(["LANGSMITH_API_KEY"], [])
    client = Client(
        api_key=settings.langsmith_api_key.get_secret_value(),
        api_url=settings.langsmith_endpoint,
    )
    with tracing_context(enabled=False):
        counts = publish_bundle(bundle, client, application_project=settings.langsmith_project)
    client.flush()
    return counts


def main(argv: list[str] | None = None, env_file: str | None = ".env") -> int:
    parser = argparse.ArgumentParser(description="Score a saved run; optionally upload it.")
    parser.add_argument("--results", type=Path, required=True, help="an eval_answers results file")
    parser.add_argument("--label", help="experiment name part; default: from the file name")
    parser.add_argument("--judge-results", type=Path, help="eval_judges output to include")
    parser.add_argument("--upload", action="store_true", help="send it to LangSmith")
    parser.add_argument("--confirm-dataset", help="required with --upload: the dataset name")
    args = parser.parse_args(argv)

    try:
        saved = load_results(args.results)
        require_approved(saved.set_path, "evaluate")  # before its questions are read
        cases = load_cases(saved.set_path)
        wanted = {r.case_id for r in saved.runs}
        cases = [c for c in cases if c.id in wanted]
        fingerprint = expectations_for(DOCS, "unused", ChunkingConfig()).kb_fingerprint
        label = args.label or default_label(args.results)
        reference_path = reference_file(saved.set_path)  # the dataset's own, if pinned
        references = load_references(reference_path)
        bundle = build_bundle(
            saved,
            cases,
            references,
            label=label,
            current_kb_fingerprint=fingerprint,
            judge_scores=_load_judge_scores(args.judge_results),
            reference_version=load_reference_version(reference_path),
        )
    except (DatasetRefused, NotSyntheticError, ValueError, OSError, KeyError) as exc:
        print(f"Refused: {exc}")
        return 2

    partial_only = {c for c, r in references.items() if r.basis == "partial_only"}
    print(markdown_summary(summarise_scores(cases, saved.runs, partial_only)))
    print(f"\nProvenance: {json.dumps(bundle.provenance, indent=2)}")
    folder = RUNS_DIR / f"publish-{label}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "bundle.json").write_text(json.dumps(bundle.as_dict(), indent=2), encoding="utf-8")
    print(f"\nPrepared {bundle_counts(bundle)} in {folder / 'bundle.json'}")
    print(f"Dataset name: {bundle.dataset_name}")

    if not args.upload:
        print("Nothing was uploaded.")
        return 0
    try:
        require_approved(saved.set_path, "publish")
    except DatasetRefused as exc:
        print(f"Not uploaded: {exc}")
        return 2
    draft = unapproved_references({c.id for c in cases}, references)
    if draft:
        print(f"Not uploaded: {len(draft)} questions have unapproved reference facts.")
        return 2
    if args.confirm_dataset != bundle.dataset_name:
        print("Not uploaded: --confirm-dataset must repeat the dataset name above.")
        return 2
    try:
        counts = _upload(bundle, env_file)
    except ConfigurationError as exc:
        print(exc)
        return 2
    print(f"Uploaded {counts}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
