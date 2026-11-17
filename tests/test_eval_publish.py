"""Publishing stays offline by default, synthetic, and apart from real traces and held-out data."""

import inspect
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from langsmith import Client

from smartdesk.evaluation.guard import FROZEN_SHA256, require_approved, text_sha256
from smartdesk.evaluation.judges import Reference, load_references
from smartdesk.evaluation.publish import (
    Bundle,
    NotSyntheticError,
    assert_synthetic,
    build_bundle,
    bundle_counts,
    publish_bundle,
)
from smartdesk.evaluation.scoring import SavedResults
from smartdesk.observability import tracing
from smartdesk.observability.tracing import redact
from smartdesk.tools import eval_publish
from smartdesk.tools.eval_answers import Case, Run, load_cases

ROOT = Path(__file__).parent.parent
HELDOUT = ROOT / "evaluation" / "heldout-set.yaml"
TUNING = Path("evaluation/retrieval-set.yaml")
CASE = Case("answerable", "HR-Q01", "How many sick leaves per year?", (("HR-01#sick-leave",),))
REFERENCES = {"HR-Q01": Reference(("8 days.",), ("HR-01#sick-leave",))}


@pytest.fixture(autouse=True)
def _repository_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(ROOT)


def run(repeat: int = 1, **fields: Any) -> Run:
    fields.setdefault("intent", "knowledge_base_question")
    fields.setdefault("reply_text", "You get 8 days.")
    return Run("HR-Q01", "answerable", "dense", repeat, **fields)


def saved(*runs: Run, kb: str | None = "abc", set_path: Path = TUNING) -> SavedResults:
    return SavedResults(Path("answers-x.json"), set_path, list(runs), kb, None, True)


def bundle(*runs: Run, **kwargs: Any) -> Bundle:
    return build_bundle(
        saved(*(runs or (run(),))),
        [CASE],
        REFERENCES,
        label="x",
        current_kb_fingerprint="abc",
        **kwargs,
    )


class FakeLangSmith:
    """Accepts only calls the installed SDK's real signatures accept."""

    def __init__(self, *, dataset_exists: bool = False, existing: tuple[str, ...] = ()) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.dataset_exists = dataset_exists
        self.existing = existing
        self.id = "dataset-id"

    def _call(self, method: str, *args: Any, **kwargs: Any) -> None:
        inspect.signature(getattr(Client, method)).bind(self, *args, **kwargs)
        self.calls.append((method, (args, kwargs)))

    def named(self, method: str) -> list[Any]:
        return [call for name, call in self.calls if name == method]

    def has_dataset(self, *, dataset_name: str) -> bool:
        self._call("has_dataset", dataset_name=dataset_name)
        return self.dataset_exists

    def read_dataset(self, *, dataset_name: str) -> Any:
        self._call("read_dataset", dataset_name=dataset_name)
        return SimpleNamespace(id=self.id)

    def create_dataset(self, dataset_name: str, *, description: str, metadata: dict) -> Any:  # type: ignore[type-arg]
        self._call("create_dataset", dataset_name, description=description, metadata=metadata)
        return SimpleNamespace(id=self.id)

    def list_examples(self, *, dataset_id: Any) -> Any:
        self._call("list_examples", dataset_id=dataset_id)
        return [SimpleNamespace(id=e) for e in self.existing]

    def create_examples(self, *, dataset_id: Any, examples: list[dict[str, Any]]) -> Any:
        self._call("create_examples", dataset_id=dataset_id, examples=examples)

    def create_project(self, project_name: str, **kwargs: Any) -> Any:
        self._call("create_project", project_name, **kwargs)

    def create_run(self, name: str, inputs: dict[str, Any], run_type: Any, **kwargs: Any) -> Any:
        self._call("create_run", name, inputs, run_type, **kwargs)

    def create_feedback(self, run_id: Any, key: str, **kwargs: Any) -> Any:
        self._call("create_feedback", run_id, key, **kwargs)


def test_the_bundle_has_the_question_labels_scores_and_provenance() -> None:
    result = bundle(run(retrieved_chunks=["HR-01#sick-leave"], latency_ms=900.0))

    example = result.examples[0]
    assert example["inputs"] == {"question": CASE.query}
    assert example["outputs"]["reference_facts"] == ["8 days."]
    assert example["metadata"]["synthetic"] is True
    feedback = {f["key"]: f["score"] for f in result.experiments[0]["runs"][0]["feedback"]}
    assert feedback["retrieval_hit_at_1"] == 1.0
    assert feedback["latency_seconds"] == 0.9
    assert result.provenance["run_used_current_kb"] is True


def test_truncated_replies_are_marked_and_counted() -> None:
    result = bundle(run(reply_text="", reply_start="You get"))

    outputs = result.experiments[0]["runs"][0]["outputs"]
    assert outputs["reply"] == "You get"
    assert outputs["reply_truncated"] is True
    assert result.provenance["truncated_replies"] == 1


def test_an_unknown_knowledge_base_is_reported_not_assumed() -> None:
    result = build_bundle(
        saved(run(), kb=None), [CASE], REFERENCES, label="x", current_kb_fingerprint="abc"
    )

    assert result.provenance["run_used_current_kb"] is None
    assert result.provenance["labels_changed_since_run"] is None


def test_judge_scores_are_added_only_to_their_own_run() -> None:
    result = bundle(
        run(1),
        run(2),
        judge_scores={("groundedness", "dense", "HR-Q01", 2): 0.5},
    )

    first, second = result.experiments[0]["runs"]
    assert "judge_groundedness" not in {f["key"] for f in first["feedback"]}
    assert {f["key"]: f["score"] for f in second["feedback"]}["judge_groundedness"] == 0.5


def test_ids_are_stable_so_a_repeat_upload_cannot_duplicate() -> None:
    first, second = bundle(), bundle()

    assert first.examples[0]["id"] == second.examples[0]["id"]
    assert first.experiments[0]["runs"][0]["id"] == second.experiments[0]["runs"][0]["id"]
    assert (
        first.experiments[0]["runs"][0]["feedback"][0]["id"]
        == second.experiments[0]["runs"][0]["feedback"][0]["id"]
    )


@pytest.mark.parametrize(
    "text",
    [
        "Contact jane@gmail.com",
        "key lsv2_pt_0123456789abcdef",
        "token sk-abcdefghijklmnop",
        "ATATT3xFfGF0abcdef",
    ],
)
def test_real_looking_data_is_refused(text: str) -> None:
    with pytest.raises(NotSyntheticError):
        bundle(run(reply_text=text))


def test_fictional_addresses_are_allowed() -> None:
    assert_synthetic(bundle(run(reply_text="Write to it-help@novatech.example.")))


def test_upload_makes_the_expected_calls_through_real_signatures() -> None:
    client = FakeLangSmith()
    result = bundle(run())

    counts = publish_bundle(result, client, application_project="smartdesk")

    assert counts["examples"] == 1
    assert counts["runs"] == 1
    assert counts["feedback"] == bundle_counts(result)["feedback"]
    (_, project_kwargs) = client.named("create_project")[0]
    assert project_kwargs["reference_dataset_id"] == client.id
    (_, run_kwargs) = client.named("create_run")[0]
    assert run_kwargs["reference_example_id"] == result.examples[0]["id"]
    assert run_kwargs["project_name"].startswith("smartdesk-eval-")


def test_a_repeat_upload_sends_no_duplicate_examples() -> None:
    result = bundle(run())
    client = FakeLangSmith(dataset_exists=True, existing=(result.examples[0]["id"],))

    assert publish_bundle(result, client, application_project="smartdesk")["examples"] == 0
    assert client.named("create_dataset") == []
    assert client.named("create_examples") == []


@pytest.mark.parametrize("project", ["smartdesk", "other-project"])
def test_the_application_trace_project_is_refused(project: str) -> None:
    result = bundle(run())
    result.experiments[0]["name"] = project
    client = FakeLangSmith()

    with pytest.raises(ValueError, match="separate evaluation project"):
        publish_bundle(result, client, application_project="smartdesk")
    assert client.calls == []


def test_a_dataset_outside_the_evaluation_prefix_is_refused() -> None:
    client = FakeLangSmith()

    with pytest.raises(ValueError, match="must start with"):
        publish_bundle(replace(bundle(run()), dataset_name="real"), client, application_project="x")
    assert client.calls == []


def test_publishing_leaves_production_tracing_and_redaction_alone() -> None:
    assert not tracing.enabled()

    publish_bundle(bundle(run()), FakeLangSmith(), application_project="smartdesk")

    assert not tracing.enabled()
    assert redact({"question": "secret", "reply": "secret"}) == {"content": "redacted"}


@pytest.fixture
def results_file(tmp_path: Path) -> Path:
    path = tmp_path / "answers-x.json"
    path.write_text(
        json.dumps(
            {
                "set": "evaluation/retrieval-set.yaml",
                "runs": [
                    {
                        "case_id": "HR-Q01",
                        "group": "answerable",
                        "config": "dense",
                        "repeat": 1,
                        "intent": "knowledge_base_question",
                        "latency_ms": 10.0,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("tried to reach LangSmith")

    monkeypatch.setattr(eval_publish, "Client", refuse)
    monkeypatch.setattr(eval_publish, "RUNS_DIR", tmp_path / "runs")


@pytest.mark.usefixtures("no_network")
def test_the_tool_is_offline_by_default(
    results_file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert eval_publish.main(["--results", str(results_file), "--label", "t"], env_file=None) == 0

    output = capsys.readouterr().out
    assert "Nothing was uploaded." in output
    assert (tmp_path / "runs" / "publish-t" / "bundle.json").is_file()


@pytest.mark.usefixtures("no_network")
@pytest.mark.parametrize("extra", [["--upload"], ["--upload", "--confirm-dataset", "wrong"]])
def test_an_upload_needs_the_exact_dataset_name(results_file: Path, extra: list[str]) -> None:
    arguments = ["--results", str(results_file), "--label", "t", *extra]

    assert eval_publish.main(arguments, env_file=None) == 2


@pytest.mark.usefixtures("no_network")
def test_the_tool_refuses_the_held_out_set(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "answers-h.json"
    path.write_text(json.dumps({"set": "evaluation/heldout-set.yaml", "runs": []}), "utf-8")

    assert eval_publish.main(["--results", str(path)], env_file=None) == 2
    assert "Refused" in capsys.readouterr().out


@pytest.mark.heldout_checksum
def test_the_frozen_file_is_unchanged() -> None:
    """The test suite is the one place that reads the held-out file, to check its hash."""
    assert text_sha256(HELDOUT) == FROZEN_SHA256


def test_the_real_sets_pass_the_guard() -> None:
    for name in (
        "retrieval-set.yaml",
        "kb-expansion-set.yaml",
        "behaviour-controls.yaml",
        "pilot-set.yaml",
    ):
        require_approved(Path("evaluation") / name, "evaluate")
    require_approved(Path("evaluation/pilot-set.yaml"), "publish")


@pytest.mark.usefixtures("no_network")
def test_an_upload_of_a_set_not_approved_for_publishing_is_refused(
    results_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["--results", str(results_file), "--upload", "--confirm-dataset", "anything"]

    assert eval_publish.main(arguments, env_file=None) == 2
    assert "approved for evaluate only, not publish" in capsys.readouterr().out


def test_the_pilot_set_copies_its_sources_and_has_references() -> None:
    sources = {
        c.id: c
        for name in ("retrieval-set.yaml", "kb-expansion-set.yaml")
        for c in load_cases(Path("evaluation") / name)
    }
    pilot = load_cases(Path("evaluation/pilot-set.yaml"))
    references = load_references(Path("evaluation/reference-facts.yaml"))

    assert len(pilot) == 12
    assert sum(c.group == "gap" for c in pilot) == 3
    for case in pilot:
        assert case == sources[case.id], case.id
        assert case.id in references, case.id


def test_judge_scores_are_labelled_and_missing_ones_stay_missing() -> None:
    judged = bundle(run(), judge_scores={("groundedness", "dense", "HR-Q01", 1): 1.0})
    unjudged = bundle(run())

    item = next(
        f for f in judged.experiments[0]["runs"][0]["feedback"] if f["key"] == "judge_groundedness"
    )
    assert item["comment"] == "uncalibrated"
    assert judged.provenance["judge_status"] == "uncalibrated"
    assert unjudged.provenance["judge_status"] == "not run"
    assert not any(
        f["key"].startswith("judge_") for f in unjudged.experiments[0]["runs"][0]["feedback"]
    )


def test_the_uncalibrated_label_reaches_langsmith() -> None:
    client = FakeLangSmith()
    judged = bundle(run(), judge_scores={("groundedness", "dense", "HR-Q01", 1): 1.0})

    publish_bundle(judged, client, application_project="smartdesk")

    comments = {args[1]: kwargs["comment"] for args, kwargs in client.named("create_feedback")}
    assert comments["judge_groundedness"] == "uncalibrated"
    assert comments["routing_intent"] is None  # deterministic scores carry no such label


@pytest.fixture
def pilot_results(tmp_path: Path) -> Path:
    path = tmp_path / "answers-pilot.json"
    run = {
        "case_id": "IT-Q01",
        "group": "answerable",
        "config": "dense",
        "repeat": 1,
        "intent": "knowledge_base_question",
        "coverage": "answered",
        "reply_text": "Use the Self-Service Password Portal.",
        "latency_ms": 10.0,
    }
    path.write_text(json.dumps({"set": "evaluation/pilot-set.yaml", "runs": [run]}), "utf-8")
    return path


@pytest.mark.usefixtures("no_network")
def test_the_pinned_pilot_passes_every_upload_guard_before_the_name_check(
    pilot_results: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["--results", str(pilot_results), "--upload", "--confirm-dataset", "wrong"]

    assert eval_publish.main(arguments, env_file=None) == 2
    output = capsys.readouterr().out
    assert "--confirm-dataset must repeat the dataset name" in output
    assert "smartdesk-eval-synthetic-pilot-set-" in output


@pytest.mark.usefixtures("no_network")
def test_an_upload_with_unapproved_reference_facts_is_refused(
    pilot_results: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = {"IT-Q01": Reference(("Use the portal.",), ("IT-01#a",))}  # status: draft
    monkeypatch.setattr(eval_publish, "load_references", lambda _path: draft)
    arguments = ["--results", str(pilot_results), "--upload", "--confirm-dataset", "x"]

    assert eval_publish.main(arguments, env_file=None) == 2
    assert "1 questions have unapproved reference facts" in capsys.readouterr().out


def test_each_dataset_uses_the_reference_file_its_approval_pins() -> None:
    """D-32: the tools read `guard.reference_file(set)`, never one fixed file."""
    from smartdesk.evaluation.guard import EVALUATION, load_manifest, reference_file

    for name, approval in load_manifest().items():
        expected = approval.references.file if approval.references else "reference-facts.yaml"
        assert reference_file(Path("evaluation") / name) == EVALUATION / expected, name
    assert reference_file(Path("evaluation/pilot-set.yaml")).name == "reference-facts.yaml"


def test_the_tools_no_longer_hard_code_a_reference_file() -> None:
    from smartdesk.tools import eval_judges

    for tool in (eval_publish, eval_judges):
        assert not hasattr(tool, "REFERENCES"), tool.__name__
        assert "reference_file(saved.set_path)" in inspect.getsource(tool.main)



def test_long_latency_uses_seconds_within_langsmith_numeric_limit():
    result = bundle(run(latency_ms=122049.5))
    feedback = {f["key"]: f["score"] for f in result.experiments[0]["runs"][0]["feedback"]}
    assert feedback["latency_seconds"] == 122.0495
    assert "latency_ms" not in feedback
