"""Automatic evaluation is isolated, bounded, checkpointed and verified. No live APIs."""

import threading
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import SecretStr

from smartdesk.evaluation import answer_run, judges
from smartdesk.observability.logging import log_event
from test_answer_quality import fixture_run
from test_eval_judges import FakeClient, answered, plan


def test_generation_two_workers_keep_usage_and_sessions_isolated(tmp_path, monkeypatch):
    source, settings, store, token, path = fixture_run(tmp_path, monkeypatch)
    first = answer_run.approved_cases(path)[0].query
    barrier = threading.Barrier(2)
    lock = threading.Lock()
    activity = {"active": 0, "peak": 0, "closed": 0}

    class Clone:
        def start_session(self):
            return object()

        def send_message(self, session, query):
            with lock:
                activity["active"] += 1
                activity["peak"] = max(activity["peak"], activity["active"])
            if query != first:
                barrier.wait(timeout=5)
            log_event(
                "llm_call", component="openai:gpt-4o-mini", tokens={"input": 10, "output": 10}
            )
            with lock:
                activity["active"] -= 1
            return SimpleNamespace(text="Test reply", citations=[])

        def session_view(self, session):
            return SimpleNamespace(offer_open=False)

        def end_session(self, session):
            with lock:
                activity["closed"] += 1

    monkeypatch.setattr(source, "evaluation_service", Clone)
    answer_run.generate_answers(
        store, token, "test", source, settings, path, 5, 120, 0.5, lambda *a: None, workers=2
    )
    saved = store.list_for("test")[0]
    assert activity["peak"] == 2
    assert activity["closed"] == 5
    assert len(saved["results"]) == 5
    assert all(r["llm_calls"] == 1 for r in saved["results"])
    assert all(r["tokens"] == {"gpt-4o-mini": [10, 10]} for r in saved["results"])


def test_one_click_runs_judging_then_upload_once(tmp_path, monkeypatch):
    source, settings, store, token, path = fixture_run(tmp_path, monkeypatch)
    settings.langsmith_api_key = SecretStr("fake")
    stages = []

    def judge(store, owner, run, settings, limit, progress, **kwargs):
        assert kwargs["workers"] == 2
        stages.append("judging")
        run.update(judge_status="completed", judge_total=1, judges=[{"score": 1}])
        return True

    def publish(store, owner, run, settings):
        assert run["judge_status"] == "completed"
        stages.append("upload")
        run["langsmith_url"] = "https://smith.langchain.com/test"

    monkeypatch.setattr(answer_run, "judge_answers", judge)
    monkeypatch.setattr(answer_run, "publish_answers", publish)
    assert answer_run.run_answer_evaluation(
        store, token, "test", source, settings, path, 5, 120, 0.5
    )
    saved = store.list_for("test")[0]
    assert saved["pipeline_status"] == "completed"
    assert saved["automatic_evaluation"] is True
    assert stages == ["judging", "upload"]
    assert not answer_run.run_answer_evaluation(
        store, token, "test", source, settings, path, 5, 120, 0.5
    )
    assert stages == ["judging", "upload"]


def test_verification_requires_predictions_and_all_feedback(monkeypatch):
    bundle = SimpleNamespace(
        experiments=[
            dict(name="test", runs=[dict(id="run", feedback=[dict(id="feedback", score=1)])])
        ]
    )
    feedback = []
    client = SimpleNamespace(
        list_runs=lambda **kw: [SimpleNamespace(id="run")],
        list_feedback=lambda **kw: feedback,
    )
    monkeypatch.setattr(answer_run.time, "sleep", lambda *a: None)
    with pytest.raises(RuntimeError, match="read-back"):
        answer_run.verify_answer_upload(client, bundle)
    feedback.append(SimpleNamespace(id="feedback", score=1))
    answer_run.verify_answer_upload(client, bundle)


def test_judge_workers_parallel_with_serial_callbacks_and_budget():
    lock, barrier = threading.Lock(), threading.Barrier(2)
    activity = {"calls": 0, "active": 0, "peak": 0}

    class Client(FakeClient):
        def complete_structured(self, *args, **kwargs):
            with lock:
                activity["calls"] += 1
                number = activity["calls"]
                activity["active"] += 1
                activity["peak"] = max(activity["peak"], activity["active"])
            if number <= 2:
                barrier.wait(timeout=5)
            result = super().complete_structured(*args, **kwargs)
            with lock:
                activity["active"] -= 1
            return result

    client: Any = Client()
    tasks = plan([answered()]).tasks
    callbacks = []
    records, spent, finished = judges.run_judges_parallel(
        tasks, client, max_cost=1, on_result=lambda r: callbacks.append(threading.get_ident())
    )
    assert finished and len(records) == len(tasks)
    assert activity["peak"] == 2
    assert set(callbacks) == {threading.get_ident()}
    assert spent > 0
    empty, _, finished = judges.run_judges_parallel(tasks, client, max_cost=0)
    assert not empty and not finished


def test_upload_failure_retains_scores_and_retry_never_regenerates(tmp_path, monkeypatch):
    source, settings, store, token, path = fixture_run(tmp_path, monkeypatch)
    settings.langsmith_api_key = SecretStr("fake")
    stages = []

    def judge(store, owner, run, *args, **kwargs):
        stages.append("judge")
        run.update(judge_status="completed", judges=[{"score": 1}])
        return True

    def publish(store, owner, run, settings):
        stages.append("upload")
        if stages.count("upload") == 1:
            raise ConnectionError("mock network failure")
        run.update(langsmith_verified=True, langsmith_url="https://smith.langchain.com/test")

    monkeypatch.setattr(answer_run, "judge_answers", judge)
    monkeypatch.setattr(answer_run, "publish_answers", publish)
    answer_run.run_answer_evaluation(store, token, "test", source, settings, path, 5, 120, 0.5)
    saved = store.list_for("test")[0]
    assert saved["pipeline_status"] == "needs_attention"
    assert saved["langsmith_sync"] == "failed"
    assert len(saved["results"]) == 5 and len(saved["judges"]) == 1
    answer_run.sync_answer_runs(store, "test", settings)
    assert stages == ["judge", "upload"]
    answer_run.sync_answer_runs(store, "test", settings, retry_id=token)
    assert stages == ["judge", "upload", "upload"]
    assert store.list_for("test")[0]["pipeline_status"] == "completed"
