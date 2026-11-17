"""Only pinned, explicitly approved datasets reach the evaluation tools (Owner, 2026-11-05).

None of these tests opens the frozen held-out file. The approved-file cases use a temporary
`evaluation/` folder with its own manifest; the real repository is used only to check the real
manifest and that refusing the held-out set needs no read of it.
"""

import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from smartdesk.evaluation import guard
from smartdesk.evaluation.guard import DatasetRefused, load_manifest, require_approved, text_sha256
from smartdesk.tools import eval_answers, eval_judges, eval_publish, eval_retrieval

ROOT = Path(__file__).parent.parent
SET = "answerable:\n  - {id: A-1, query: 'How do I reset my password?', relevant: [IT-01#x]}\n"


# --- the held-out file is never opened --------------------------------------------------------

_opened: list[str] = []


def _audit(event: str, args: tuple[object, ...]) -> None:
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        path = os.fsdecode(args[0]).replace("\\", "/").lower()  # type: ignore[arg-type]
        if path.endswith("evaluation/heldout-set.yaml"):
            _opened.append(path)


sys.addaudithook(_audit)  # audit hooks can't be removed; this one only records


@pytest.fixture
def no_heldout_reads() -> Iterator[None]:
    _opened.clear()
    yield
    assert _opened == [], "the held-out file was opened"


@pytest.mark.usefixtures("no_heldout_reads")
@pytest.mark.parametrize("use", guard.USES)
def test_the_held_out_set_is_refused_by_name_without_being_opened(use: guard.Use) -> None:
    for path in (Path("evaluation/heldout-set.yaml"), ROOT / "evaluation" / "heldout-set.yaml"):
        with pytest.raises(DatasetRefused, match="frozen held-out set"):
            require_approved(path, use)


@pytest.mark.usefixtures("no_heldout_reads")
def test_every_tool_refuses_the_held_out_set_without_opening_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(eval_answers, "RUNS_DIR", tmp_path)
    results = tmp_path / "answers-h.json"
    results.write_text(json.dumps({"set": "evaluation/heldout-set.yaml", "runs": []}), "utf-8")

    assert eval_answers.main(["--set", "evaluation/heldout-set.yaml"], env_file=None) == 2
    assert eval_retrieval.main(["--set", "evaluation/heldout-set.yaml"], env_file=None) == 2
    assert eval_publish.main(["--results", str(results)], env_file=None) == 2
    assert eval_judges.main(["--results", str(results)], env_file=None) == 2
    assert list(tmp_path.iterdir()) == [results]  # no run folder was created
    assert capsys.readouterr().out.count("frozen held-out set") == 4


def test_a_routine_test_cannot_open_the_held_out_set(monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite-wide block in conftest.py refuses before the file is opened (D-30)."""
    monkeypatch.chdir(ROOT)
    for path in (ROOT / "evaluation" / "heldout-set.yaml", Path("evaluation/heldout-set.yaml")):
        with pytest.raises(PermissionError, match="routine test tried to open"):
            path.read_bytes()


@pytest.mark.usefixtures("no_heldout_reads")
def test_the_real_manifest_never_lists_the_held_out_set() -> None:
    approvals = load_manifest()

    assert guard.HELDOUT_NAME not in approvals
    assert guard.FROZEN_SHA256 not in {a.sha256 for a in approvals.values()}


# --- the real approvals -----------------------------------------------------------------------


@pytest.mark.usefixtures("no_heldout_reads")
def test_only_explicitly_approved_sets_may_be_judged_or_published() -> None:
    approvals = load_manifest()

    # Explicitly approved UI evaluation sets retain their separate publish/judge permissions.
    assert {name for name, a in approvals.items() if {"judge", "publish"} & a.uses} == {
        "pilot-set.yaml",
        "rag-eval-2-set.yaml",
        "routing-synthetic-v1.yaml",
        "answer-quality-60.yaml",
        "retrieval-checks-v1.yaml",
    }
    assert approvals["routing-synthetic-v1.yaml"].uses == {"evaluate", "publish"}
    assert approvals["retrieval-checks-v1.yaml"].uses == {"evaluate", "publish"}
    with pytest.raises(DatasetRefused):
        require_approved(Path("evaluation/retrieval-checks-v1.yaml"), "judge")
    with pytest.raises(DatasetRefused):
        require_approved(Path("evaluation/routing-synthetic-v1.yaml"), "judge")
    assert approvals["pilot-set.yaml"].version == "1.1"
    pin = approvals["pilot-set.yaml"].references
    assert pin is not None and (pin.file, pin.version) == ("reference-facts.yaml", "1.2")
    for name in approvals:
        require_approved(Path("evaluation") / name, "evaluate")
    for use in ("judge", "publish"):
        require_approved(Path("evaluation/pilot-set.yaml"), use)  # type: ignore[arg-type]
        with pytest.raises(DatasetRefused, match="approved for evaluate only"):
            require_approved(Path("evaluation/retrieval-set.yaml"), use)  # type: ignore[arg-type]


# --- a temporary evaluation folder ------------------------------------------------------------


class Evaluation:
    def __init__(self, root: Path) -> None:
        self.folder = root / "evaluation"
        self.folder.mkdir()
        self.dataset = self.folder / "pilot-set.yaml"
        self.dataset.write_text(f'meta:\n  version: "1.0"\n\n{SET}', "utf-8")
        self.references = self.folder / "reference-facts.yaml"
        self.references.write_text('meta:\n  version: "1.2"\nanswerable: {}\ngap: {}\n', "utf-8")
        self.approve(sha256=text_sha256(self.dataset))

    def approve(self, **entry: object) -> None:
        pin = {"file": "reference-facts.yaml", "version": "1.2"}
        pin["sha256"] = text_sha256(self.references)
        values = {"version": "1.0", "uses": ["evaluate", "judge", "publish"], "references": pin}
        values.update(entry)
        manifest = {"datasets": {"pilot-set.yaml": values}}
        (self.folder / "approved-datasets.yaml").write_text(yaml.safe_dump(manifest), "utf-8")


@pytest.fixture
def evaluation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Evaluation:
    made = Evaluation(tmp_path)
    monkeypatch.setattr(guard, "ROOT", tmp_path)
    monkeypatch.setattr(guard, "EVALUATION", made.folder)
    monkeypatch.setattr(guard, "MANIFEST", made.folder / "approved-datasets.yaml")
    return made


def test_an_unchanged_approved_dataset_is_accepted(evaluation: Evaluation) -> None:
    require_approved(Path("evaluation/pilot-set.yaml"), "publish")
    require_approved(evaluation.dataset, "publish")


def test_a_modified_dataset_is_refused(evaluation: Evaluation) -> None:
    evaluation.dataset.write_text(evaluation.dataset.read_text("utf-8") + "# edited\n", "utf-8")

    with pytest.raises(DatasetRefused, match="doesn't match its approved checksum"):
        require_approved(evaluation.dataset, "evaluate")


def test_line_endings_alone_are_not_a_modification(evaluation: Evaluation) -> None:
    lf = evaluation.dataset.read_bytes().replace(b"\r\n", b"\n")
    evaluation.dataset.write_bytes(lf)
    evaluation.approve(sha256=text_sha256(evaluation.dataset))
    evaluation.dataset.write_bytes(lf.replace(b"\n", b"\r\n"))

    require_approved(evaluation.dataset, "evaluate")


def test_a_version_that_differs_from_the_approved_one_is_refused(evaluation: Evaluation) -> None:
    evaluation.approve(sha256=text_sha256(evaluation.dataset), version="1.1")

    with pytest.raises(DatasetRefused, match=r"version 1\.0, not the approved 1\.1"):
        require_approved(evaluation.dataset, "evaluate")


def test_an_unexpected_dataset_is_refused(evaluation: Evaluation) -> None:
    other = evaluation.folder / "my-new-set.yaml"
    other.write_text(SET, "utf-8")

    with pytest.raises(DatasetRefused, match="isn't an approved evaluation dataset"):
        require_approved(other, "evaluate")


def test_an_approved_name_outside_the_evaluation_folder_is_refused(
    evaluation: Evaluation, tmp_path: Path
) -> None:
    copy = tmp_path / "elsewhere" / "pilot-set.yaml"
    copy.parent.mkdir()
    copy.write_bytes(evaluation.dataset.read_bytes())

    with pytest.raises(DatasetRefused, match=r"only approved at evaluation/pilot-set\.yaml"):
        require_approved(copy, "evaluate")


def test_frozen_content_under_an_approved_name_is_refused(
    evaluation: Evaluation, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A stand-in for the frozen hash, so this test never needs the held-out file's content. The
    # manifest pins other content, as a renamed copy of the frozen file would never be approved.
    monkeypatch.setattr(guard, "FROZEN_SHA256", text_sha256(evaluation.dataset))
    evaluation.approve(sha256="0" * 64)

    with pytest.raises(DatasetRefused, match="content of the frozen held-out set"):
        require_approved(evaluation.dataset, "evaluate")


@pytest.mark.parametrize(
    "entry",
    [{"name": "heldout-set.yaml"}, {"sha256": guard.FROZEN_SHA256}],
)
def test_a_manifest_that_lists_the_held_out_set_is_refused(
    evaluation: Evaluation, entry: dict[str, str]
) -> None:
    values = {"sha256": entry.get("sha256", "x"), "uses": ["evaluate"]}
    manifest = {"datasets": {entry.get("name", "pilot-set.yaml"): values}}
    (evaluation.folder / "approved-datasets.yaml").write_text(yaml.safe_dump(manifest), "utf-8")

    with pytest.raises(DatasetRefused, match="must never list the held-out set"):
        load_manifest()


def test_a_refusal_never_contains_a_question(evaluation: Evaluation) -> None:
    evaluation.dataset.write_text(SET.replace("reset", "SECRET"), "utf-8")

    with pytest.raises(DatasetRefused) as refused:
        require_approved(evaluation.dataset, "evaluate")
    assert "secret" not in str(refused.value).lower()


# --- pinned reference facts (D-31) ---------------------------------------------------------------


@pytest.mark.parametrize("use", ["judge", "publish"])
def test_judging_or_publishing_needs_the_pinned_reference_facts(
    evaluation: Evaluation, use: guard.Use
) -> None:
    evaluation.references.write_text(evaluation.references.read_text("utf-8") + "# edited\n")

    require_approved(evaluation.dataset, "evaluate")  # scoring offline doesn't use them
    with pytest.raises(DatasetRefused, match="reference checksum approved for pilot-set"):
        require_approved(evaluation.dataset, use)


def test_a_reference_version_that_differs_from_the_pin_is_refused(evaluation: Evaluation) -> None:
    evaluation.references.write_text('meta:\n  version: "1.3"\nanswerable: {}\ngap: {}\n')
    evaluation.approve(sha256=text_sha256(evaluation.dataset))
    pin = {"file": "reference-facts.yaml", "version": "1.2"}
    pin["sha256"] = text_sha256(evaluation.references)
    evaluation.approve(sha256=text_sha256(evaluation.dataset), references=pin)

    with pytest.raises(DatasetRefused, match=r"version 1\.3, not the approved 1\.2"):
        require_approved(evaluation.dataset, "judge")


def test_a_dataset_without_pinned_references_cannot_be_judged(evaluation: Evaluation) -> None:
    evaluation.approve(sha256=text_sha256(evaluation.dataset), references=None)

    require_approved(evaluation.dataset, "evaluate")
    with pytest.raises(DatasetRefused, match="no pinned reference facts"):
        require_approved(evaluation.dataset, "judge")
