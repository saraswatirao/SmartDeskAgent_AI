"""Checkpoint and resume in the evaluation harness (ticket 32). Offline: the service is a fake, so
no model, index or Jira is touched, and every set here is a temporary file."""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from smartdesk.observability.logging import LOGGER_NAME
from smartdesk.tools import eval_answers
from smartdesk.tools.eval_answers import (
    CHECKPOINT_FILE,
    EXIT_STOPPED,
    MANIFEST_FILE,
    STOP_FILE,
    Checkpoint,
    CheckpointError,
    Run,
    main,
    manifest_mismatches,
)

SET_YAML = """answerable:
  - {id: Q1, query: "one?", relevant: ["IT-01#a"]}
  - {id: Q2, query: "two?", relevant: ["IT-01#a"]}
gap:
  - {id: G1, query: "gap?"}
"""
PLANNED = 3 * 2  # 3 questions, 2 repeats, 1 configuration


class Killed(BaseException):
    """Stands in for the process being killed: nothing in the harness may catch it."""


class FakeService:
    ticketing_mode = "mock"

    def __init__(self, world: "World") -> None:
        self._world = world

    def start_session(self) -> str:
        return "session"

    def send_message(self, _session: str, query: str) -> Any:
        self._world.sent.append(query)
        self._world.before_answer(len(self._world.sent))
        logging.getLogger(LOGGER_NAME).info(
            json.dumps({"event": "llm_call", "component": "chat:gpt-4o-mini",
                        "tokens": {"input": 1_000_000, "output": 0}})
        )  # fmt: skip
        logging.getLogger(LOGGER_NAME).info(
            json.dumps({"event": "turn_completed", "intent": "knowledge_base_question",
                        "answer_coverage": "answered", "outcome": "answered"})
        )  # fmt: skip
        return SimpleNamespace(citations=[SimpleNamespace(document_id="IT-01")], text="An answer.")

    def session_view(self, _session: str) -> Any:
        return SimpleNamespace(offer_open=False)

    def new_conversation(self, _session: str) -> None:
        pass

    def close(self) -> None:
        pass


class World:
    """A temporary evaluation environment that counts every question sent to the "model"."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.runs_dir = tmp_path / "eval-runs"
        self.runs_dir.mkdir()
        self.set_path = tmp_path / "set.yaml"
        self.set_path.write_text(SET_YAML, encoding="utf-8")
        self.sent: list[str] = []
        self.services_built = 0
        self.before_answer: Callable[[int], None] = lambda count: None
        self.settings = SimpleNamespace(
            openai=lambda: SimpleNamespace(chat_models=("gpt-4o-mini",), embedding_model="embed"),
            retrieval_top_k=5,
            retrieval_min_score=0.35,
            sparse_backend="local",
            rerank_provider="llm",
            chunk_max_chars=1500,
            chunk_overlap_paragraphs=1,
            model_copy=lambda update: SimpleNamespace(**update),
        )

        def build(_settings: Any) -> FakeService:
            self.services_built += 1
            return FakeService(self)

        monkeypatch.setattr(eval_answers, "RUNS_DIR", self.runs_dir)
        monkeypatch.setattr(eval_answers, "TUNING_SET", self.set_path)
        monkeypatch.setattr(eval_answers, "build_service", build)
        monkeypatch.setattr(eval_answers, "load_settings", lambda _env: self.settings)
        monkeypatch.setattr(eval_answers, "_kb_fingerprint", lambda _settings: "kb-1")
        # These sets are temporary files; the approval guard is tested in test_dataset_guard.py.
        monkeypatch.setattr(eval_answers, "require_approved", lambda _path, _use: None)

    def start(self, *extra: str) -> int:
        return main(
            ["--set", str(self.set_path), "--repeats", "2", "--label", "t", *extra], env_file=None
        )

    def run_id(self) -> str:
        [folder] = [p for p in self.runs_dir.iterdir() if p.is_dir()]
        return folder.name

    def log(self) -> Path:
        return self.runs_dir / self.run_id() / CHECKPOINT_FILE

    def saved_lines(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.log().read_text("utf-8").splitlines()]

    def results(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(
            (self.runs_dir / f"answers-{self.run_id()}.json").read_text("utf-8")
        )
        return loaded

    def kill_at(self, call: int) -> None:
        def kill(count: int) -> None:
            if count == call:
                raise Killed

        self.before_answer = kill

    def killed_run(self, call: int) -> None:
        self.kill_at(call)
        with pytest.raises(Killed):
            self.start()
        self.before_answer = lambda count: None


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    return World(tmp_path, monkeypatch)


def test_each_finished_run_is_saved_before_the_next_one_starts(world: World) -> None:
    seen: list[int] = []

    def watch(count: int) -> None:
        if count > 1:
            seen.append(len(world.saved_lines()))

    world.before_answer = watch

    assert world.start() == 0
    assert seen == list(range(1, PLANNED))


def test_a_killed_process_loses_only_the_run_in_flight(world: World) -> None:
    world.killed_run(call=4)

    assert [(r["repeat"], r["case_id"]) for r in world.saved_lines()] == [
        (1, "Q1"),
        (1, "Q2"),
        (1, "G1"),
    ]


def test_resume_makes_only_the_missing_calls_and_gives_full_results(world: World) -> None:
    world.killed_run(call=4)
    sent_before = len(world.sent)

    assert main(["--resume", world.run_id()], env_file=None) == 0

    assert len(world.sent) - sent_before == PLANNED - 3  # the three saved runs aren't repeated
    results = world.results()
    assert results["complete"] is True and len(results["runs"]) == PLANNED
    assert {(r["repeat"], r["case_id"]) for r in results["runs"]} == {
        (repeat, case) for repeat in (1, 2) for case in ("Q1", "Q2", "G1")
    }


def test_a_resumed_run_is_flagged_because_its_latencies_span_sessions(world: World) -> None:
    world.killed_run(call=4)  # a killed session still counts

    assert main(["--resume", world.run_id()], env_file=None) == 0

    results = world.results()
    assert results["resumed"] is True and len(results["sessions"]) == 2


def test_an_uninterrupted_run_is_not_flagged_as_resumed(world: World) -> None:
    assert world.start() == 0

    assert world.results()["resumed"] is False


def test_resuming_a_complete_run_builds_no_service_and_calls_nothing(world: World) -> None:
    assert world.start() == 0
    sent, built = len(world.sent), world.services_built

    assert main(["--resume", world.run_id()], env_file=None) == 0

    assert (len(world.sent), world.services_built) == (sent, built)


def test_an_unfinished_last_line_is_dropped_and_the_log_stays_valid(world: World) -> None:
    world.killed_run(call=4)
    with world.log().open("a", encoding="utf-8") as log:
        log.write('{"case_id": "half a recor')

    assert main(["--resume", world.run_id()], env_file=None) == 0

    assert len(world.saved_lines()) == PLANNED  # every line parses


def test_damage_in_the_middle_of_the_log_stops_the_resume(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.killed_run(call=4)
    lines = world.log().read_text("utf-8").splitlines()
    lines[1] = "not json"
    world.log().write_text("\n".join(lines) + "\n", encoding="utf-8")
    sent = len(world.sent)

    assert main(["--resume", world.run_id()], env_file=None) == 2

    assert "line 2 is damaged" in capsys.readouterr().out
    assert len(world.sent) == sent


def test_load_reports_damage_instead_of_silently_losing_runs(tmp_path: Path) -> None:
    folder = tmp_path / "run"
    folder.mkdir()
    (folder / MANIFEST_FILE).write_text("{}", encoding="utf-8")
    (folder / CHECKPOINT_FILE).write_text("not json\n", encoding="utf-8")

    with pytest.raises(CheckpointError, match="line 1"):
        Checkpoint(folder).load()


def test_failed_runs_are_tried_again_and_the_retry_replaces_them(world: World) -> None:
    def fail_second(count: int) -> None:
        if count == 2:
            raise TimeoutError

    world.before_answer = fail_second
    assert world.start() == 0
    assert sum(1 for r in world.results()["runs"] if r["error"]) == 1
    world.before_answer = lambda count: None
    sent = len(world.sent)

    assert main(["--resume", world.run_id()], env_file=None) == 0

    assert len(world.sent) - sent == 1
    runs = world.results()["runs"]
    assert len(runs) == PLANNED and not any(r["error"] for r in runs)


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (lambda m: m.setattr(eval_answers, "_kb_fingerprint", lambda _s: "kb-2"), "kb_fingerprint"),
        (lambda m: m.setattr(eval_answers, "_code_hash", lambda: "other"), "code_sha256"),
        (lambda m: m.setattr(eval_answers.retrieval_index, "KEYWORD_WEIGHT", 9.0), "hybrid"),
    ],
)
def test_resume_refuses_if_what_the_results_depend_on_changed(
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change: Callable[[pytest.MonkeyPatch], None],
    field: str,
) -> None:
    world.killed_run(call=4)
    sent = len(world.sent)
    change(monkeypatch)

    assert main(["--resume", world.run_id()], env_file=None) == 2

    assert field in capsys.readouterr().out
    assert len(world.sent) == sent


def test_resume_refuses_if_the_question_set_changed(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    world.killed_run(call=4)
    world.set_path.write_text(SET_YAML.replace("one?", "a new question?"), encoding="utf-8")

    assert main(["--resume", world.run_id()], env_file=None) == 2

    assert "set_sha256" in capsys.readouterr().out


def test_informational_manifest_fields_do_not_block_a_resume() -> None:
    saved = {"set_sha256": "a", "git_commit": "1", "git_dirty": False, "created_at": "x"}
    current = {"set_sha256": "a", "git_commit": "2", "git_dirty": True, "created_at": "y"}

    assert manifest_mismatches(saved, current) == []


def test_a_new_run_never_overwrites_an_existing_one(tmp_path: Path) -> None:
    folder = tmp_path / "run"
    Checkpoint.create(folder, {"set": "a"})

    with pytest.raises(CheckpointError, match="--resume"):
        Checkpoint.create(folder, {"set": "b"})
    assert Checkpoint(folder).manifest() == {"set": "a"}


def test_a_stop_file_finishes_the_current_run_then_writes_partial_results(world: World) -> None:
    def request_stop(count: int) -> None:
        if count == 2:
            (world.runs_dir / world.run_id() / STOP_FILE).touch()

    world.before_answer = request_stop

    assert world.start() == EXIT_STOPPED

    assert len(world.sent) == 2  # the run in flight finished; no further call was made
    results = world.results()
    assert results["complete"] is False
    assert (results["saved_runs"], results["planned_runs"]) == (2, PLANNED)
    assert STOP_FILE in results["stopped_by"]


def test_resume_clears_an_old_stop_request_and_finishes(world: World) -> None:
    def request_stop(count: int) -> None:
        if count == 2:
            (world.runs_dir / world.run_id() / STOP_FILE).touch()

    world.before_answer = request_stop
    world.start()
    world.before_answer = lambda count: None

    assert main(["--resume", world.run_id()], env_file=None) == 0

    assert world.results()["complete"] is True
    assert not (world.runs_dir / world.run_id() / STOP_FILE).exists()


def test_the_spend_limit_stops_gracefully_counting_the_whole_run(world: World) -> None:
    # Each fake run costs 1M input tokens of gpt-4o-mini: $0.15.
    assert world.start("--max-cost", "0.20") == EXIT_STOPPED
    assert len(world.sent) == 2
    assert "--max-cost" in world.results()["stopped_by"]

    # On resume the limit covers what was already spent, so no further call is made.
    assert main(["--resume", world.run_id(), "--max-cost", "0.20"], env_file=None) == EXIT_STOPPED
    assert len(world.sent) == 2


def test_summarise_rebuilds_partial_results_with_no_settings_or_service(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    world.killed_run(call=4)
    built = world.services_built

    def no_settings(_env: Any) -> None:
        raise AssertionError("--summarise must not need settings")

    monkeypatch.setattr(eval_answers, "load_settings", no_settings)

    assert main(["--summarise", world.run_id()], env_file=None) == 0

    assert world.services_built == built
    results = world.results()
    assert results["complete"] is False and results["saved_runs"] == 3
    assert "PARTIAL" in capsys.readouterr().out


def test_results_are_written_atomically(world: World) -> None:
    assert world.start() == 0

    assert not list(world.runs_dir.glob("*.tmp"))
    assert not list((world.runs_dir / world.run_id()).glob("*.tmp"))


@pytest.mark.parametrize(
    "argv",
    [
        ["--resume", "x", "--configs", "hybrid"],
        ["--summarise", "x", "--repeats", "5"],
        ["--resume", "x", "--summarise", "x"],
        ["--resume", "../outside"],
        ["--resume", "does-not-exist"],
    ],
)
def test_invalid_resume_requests_are_refused(world: World, argv: list[str]) -> None:
    assert main(argv, env_file=None) == 2
    assert world.sent == []


def test_the_saved_record_round_trips_every_run_field(tmp_path: Path) -> None:
    folder = tmp_path / "run"
    checkpoint = Checkpoint.create(folder, {})
    run = Run("Q1", "answerable", "dense", 1, tokens={"m": [1, 2]}, cited_chunks=["a"], label="x")

    checkpoint.append(run)

    assert checkpoint.load() == [run]


def test_the_call_limit_stops_gracefully_and_covers_the_whole_run(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls_per_run = 1  # the fake service logs one model call per run

    assert world.start("--max-calls", str(2 * calls_per_run)) == EXIT_STOPPED
    assert len(world.sent) == 2
    assert "--max-calls" in world.results()["stopped_by"]

    arguments = ["--resume", world.run_id(), "--max-calls", "2"]
    assert main(arguments, env_file=None) == EXIT_STOPPED
    assert len(world.sent) == 2  # calls already made count towards the limit
