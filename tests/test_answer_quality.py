"""Answer UI evaluations are isolated and all model/network work is mocked here."""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smartdesk.answering.engine import AnswerEngine
from smartdesk.app.service import ApplicationService
from smartdesk.auth import Identity
from smartdesk.config import Settings
from smartdesk.evaluation import answer_run
from smartdesk.evaluation.answer_run import DATASETS, generate_answers, judge_answers
from smartdesk.evaluation.judges import JudgeResult
from smartdesk.evaluation.routing_run import RoutingRuns
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import ScriptedLLM
from smartdesk.retrieval.index import expectations_for

ROOT = Path(__file__).parents[1]


class EmptySearch:
    def search(self, query):
        return []

    def close(self):
        pytest.fail("The live answer engine must not be closed")


def fixture_run(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(answer_run, "ROOT", tmp_path)
    llm = ScriptedLLM(
        [
            dict(
                intent="out_of_scope",
                domain="none",
                search_query="",
                ticket_topic="none",
                sub_questions=[],
                sensitive=False,
            )
        ]
        * 5
    )
    source = ApplicationService(
        llm, answers=AnswerEngine(llm, EmptySearch(), min_score=0.0), require_auth=True
    )
    settings = Settings(
        llm_provider="offline",
        kb_dir=ROOT / "knowledge-base/documents",
        index_dir=tmp_path / "index",
        embedding_model="hashing",
    )
    settings.index_dir.mkdir()
    fingerprint = expectations_for(settings.kb_dir, "hashing", ChunkingConfig()).kb_fingerprint
    (settings.index_dir / "manifest.json").write_text(json.dumps({"kb_fingerprint": fingerprint}))
    store = RoutingRuns(tmp_path / "runs.sqlite3")
    run_id = "a" * 32
    path = next(iter(DATASETS.values()))
    return source, settings, store, run_id, path


def test_generation_isolated_duplicate_safe_and_owner_scoped(tmp_path: Path, monkeypatch):
    source, settings, store, run_id, path = fixture_run(tmp_path, monkeypatch)
    assert source.evaluation_service().ticketing_mode == "mock"
    with source.authenticated(Identity("test@novatech.example")):
        session = source.start_session()
        original = source.history(session)
        assert generate_answers(
            store, run_id, "test", source, settings, path, 5, 120, 0.5, lambda n, total: None
        )
        assert source.history(session) == original
        assert not generate_answers(
            store, run_id, "test", source, settings, path, 5, 120, 0.5, lambda n, total: None
        )
    run = store.list_for("test")[0]
    assert run["status"] == "completed"
    assert len(run["results"]) == 5
    assert all(r["label"] == "misrouted" for r in run["results"])
    assert run["judges"] == []
    assert store.list_for("other") == []
    assert json.loads(answer_run.result_file(run_id).read_text())["complete"]


def test_judging_is_separate_and_duplicate_safe(tmp_path: Path, monkeypatch):
    source, settings, store, run_id, path = fixture_run(tmp_path, monkeypatch)
    generate_answers(store, run_id, "test", source, settings, path, 5, 120, 0.5, lambda n, t: None)
    run = store.list_for("test")[0]
    plan = answer_run.judging_plan(run, settings)
    assert plan.tasks
    settings = settings.model_copy(
        update={"llm_provider": "openai", "chat_model": "gpt-4o-mini", "openai_api_key": "fake"}
    )
    # Keep the SDK/client entirely mocked; verify it is constructed only on explicit judging.
    from pydantic import SecretStr

    settings.openai_api_key = SecretStr("fake")
    made = []
    monkeypatch.setattr(answer_run, "build_openai_client", lambda *args: made.append(1) or object())

    def fake_judges(tasks, client, *, max_cost, on_result):
        result = JudgeResult(
            "factual_correctness",
            tasks[0].case_id,
            tasks[0].config,
            1,
            "gpt-4o",
            "pass",
            1.0,
            "test",
            0.001,
        )
        on_result(result)
        return [result], 0.001, False

    monkeypatch.setattr(answer_run, "run_judges", fake_judges)
    assert judge_answers(store, "test", run, settings, 0.25, lambda n, t: None)
    assert not judge_answers(store, "test", run, settings, 0.25, lambda n, t: None)
    assert made == [1]
    assert store.list_for("test")[0]["judge_status"] == "partial"


def test_answer_ui_requires_consent(tmp_path: Path, monkeypatch):
    from smartdesk.llm.fake import OfflineLLM
    from smartdesk.ui import answer_quality

    store = RoutingRuns(tmp_path / "ui.sqlite3")
    monkeypatch.setattr(answer_quality, "RoutingRuns", lambda path: store)
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "openai")
    made = []
    monkeypatch.setattr(answer_quality, "run_answer_evaluation", lambda *args: made.append(1))
    app = AppTest.from_string("""
import streamlit as st
from smartdesk.ui.answer_quality import answer_quality
answer_quality(st.session_state.service, st.session_state.sid)
""")
    service = ApplicationService(OfflineLLM())
    app.session_state.service = service
    app.session_state.sid = service.start_session()
    app.run()
    assert not app.exception
    assert not any("Mock ticketing only" in item.value for item in app.caption)
    assert app.checkbox(key="sd-answer-consent").label == (
        "I approve API calls for answer generation and model judging"
    )
    assert not any("Prepare optional model judging" in item.label for item in app.checkbox)
    assert app.button(key="sd-answer-run").disabled
    assert not any(button.label == "Review run plan" for button in app.button)
    app.checkbox(key="sd-answer-consent").check().run()
    assert not app.button(key="sd-answer-run").disabled
    assert not made


def test_generation_threshold_retains_partial_results(tmp_path: Path, monkeypatch):
    from smartdesk.observability.logging import log_event

    source, settings, store, run_id, path = fixture_run(tmp_path, monkeypatch)
    original = source._llm.structured

    def counted(*args, **kwargs):
        log_event("llm_call", component="openai:gpt-4o-mini", tokens={"input": 10, "output": 10})
        return original(*args, **kwargs)

    monkeypatch.setattr(source._llm, "structured", counted)
    generate_answers(store, run_id, "test", source, settings, path, 5, 1, 0.5, lambda n, t: None)
    run = store.list_for("test")[0]
    assert len(run["results"]) == 1
    assert run["status"] == "partial"
    assert run["report"]["complete"] is False


def test_publish_saved_answers_never_repeats_generation(tmp_path: Path, monkeypatch):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    source, settings, store, run_id, path = fixture_run(tmp_path, monkeypatch)
    generate_answers(store, run_id, "test", source, settings, path, 5, 120, 0.5, lambda n, t: None)
    run = store.list_for("test")[0]
    monkeypatch.setattr(
        source, "evaluation_service", lambda: pytest.fail("Must reuse saved answers")
    )
    from pydantic import SecretStr

    settings.langsmith_api_key = SecretStr("fake")
    now = datetime.now(UTC)
    metadata_updates = []

    class FakeClient:
        def flush(self):
            pass

        def read_dataset(self, **kwargs):
            return SimpleNamespace(id="dataset")

        def read_project(self, **kwargs):
            return SimpleNamespace(
                id="project", metadata={}, url="https://smith.langchain.com/test"
            )

        def list_examples(self, **kwargs):
            return [SimpleNamespace(modified_at=now, created_at=now)]

        def update_project(self, *args, **kwargs):
            metadata_updates.append(kwargs["metadata"])

    monkeypatch.setattr(answer_run, "Client", lambda **kwargs: FakeClient())
    bundles = []
    monkeypatch.setattr(
        answer_run, "publish_bundle", lambda bundle, *args, **kwargs: bundles.append(bundle)
    )
    monkeypatch.setattr(answer_run, "verify_answer_upload", lambda *args: None)
    answer_run.publish_answers(store, "test", run, settings)
    assert len(bundles[0].examples) == 5
    assert bundles[0].experiments[0]["name"] == f"Answer Quality - 5 questions - {run_id[:8]}"
    assert bundles[0].experiments[0]["previous_name"].startswith("smartdesk-eval-answer-ui-")
    assert metadata_updates[0]["dataset_version"] == now.isoformat()
    assert store.list_for("test")[0]["langsmith_url"] == "https://smith.langchain.com/test"


def test_background_job_survives_caller_return_and_deduplicates():
    import threading
    import uuid

    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    token = uuid.uuid4().hex

    def work():
        started.set()
        assert release.wait(5)
        finished.set()

    try:
        assert answer_run.launch_job("test-owner", token, "generation", work)
        assert started.wait(5)
        assert answer_run.job_active("test-owner", token)
        assert not answer_run.launch_job("test-owner", token, "generation", work)
        assert not answer_run.job_active("other-owner", token)
    finally:
        release.set()
    assert finished.wait(5)


def test_script_interruption_marks_saved_run_interrupted(tmp_path, monkeypatch):
    source, settings, store, token, path = fixture_run(tmp_path, monkeypatch)

    class ScriptInterrupted(BaseException):
        pass

    def interrupt(n, total):
        raise ScriptInterrupted()

    with pytest.raises(ScriptInterrupted):
        generate_answers(store, token, "owner", source, settings, path, 5, 120, 1, interrupt)
    saved = store.list_for("owner")[0]
    assert saved["status"] == "interrupted"
    assert len(saved["results"]) == 1


def test_answer_auto_sync_retries_and_updates_judge_scores(tmp_path, monkeypatch):
    from pydantic import SecretStr

    source, settings, store, token, path = fixture_run(tmp_path, monkeypatch)
    generate_answers(store, token, "test", source, settings, path, 5, 120, 0.5, lambda *a: None)
    settings.langsmith_api_key = SecretStr("fake")
    calls = []

    def publish(store, owner, run, settings):
        calls.append(run["id"])
        if len(calls) == 1:
            raise ConnectionError("mock")
        run["langsmith_url"] = "https://smith.langchain.com/test"

    monkeypatch.setattr(answer_run, "publish_answers", publish)
    answer_run.sync_answer_runs(store, "other", settings)
    assert calls == []
    answer_run.sync_answer_runs(store, "test", settings)
    answer_run.sync_answer_runs(store, "test", settings)
    assert len(calls) == 1
    answer_run.sync_answer_runs(store, "test", settings, retry_id=token)
    answer_run.sync_answer_runs(store, "test", settings)
    assert len(calls) == 2
    run = store.list_for("test")[0]
    run["judges"] = [{"judge": "groundedness", "score": 1}]
    store.save(token, "test", run)
    answer_run.sync_answer_runs(store, "test", settings)
    assert len(calls) == 3


def test_automatic_judging_displays_only_scores_table(tmp_path, monkeypatch):
    from smartdesk.ui import answer_quality

    source, settings, store, token, path = fixture_run(tmp_path, monkeypatch)
    generate_answers(store, token, "test", source, settings, path, 5, 120, 0.5, lambda *a: None)
    saved = store.list_for("test")[0]
    saved.update(automatic_evaluation=True, pipeline_status="completed", judge_status="completed")
    saved["judges"] = [
        dict(
            case_id="R2-IT01",
            judge="factual_correctness",
            verdict="pass",
            score=1,
            reason="Supported by the KB",
            error=None,
            cost_usd=0.01,
        )
    ]
    store.save(token, "test", saved)
    monkeypatch.setattr(answer_quality, "sync_answer_runs", lambda *a, **kw: None)
    app = AppTest.from_string("""
import streamlit as st
from smartdesk.ui.answer_quality import answer_results
answer_results(st.session_state.store, "test", st.session_state.settings)
""")
    app.session_state.store = store
    app.session_state.settings = settings
    app.run()
    assert not app.exception
    assert not app.get("progress")
    assert not app.get("download_button")
    assert not any("Includes automatic model judging" in item.value for item in app.caption)
    labels = app.selectbox(key="sd-answer-result-id").options
    assert labels[0].startswith("Answer Quality-")
    assert "questions" not in labels[0]
    assert "Completed" not in labels[0]
    assert "|" not in labels[0]
    assert ".yaml" not in labels[0]
    assert "PST" in labels[0] or "PDT" in labels[0]
    assert not any("0 partial" in c.value for c in app.caption)
    assert not any(b.label == "Run model judging" for b in app.button)
    table = app.dataframe[0].value
    assert list(table.columns) == ["Case", "Check", "Result", "Score", "Reason", "Error"]
    assert table.iloc[0]["Check"] == "Correctness"
    assert table.iloc[0]["Score"] == 1
    categories = app.dataframe[2].value
    assert sum(row["Questions"] for row in categories.to_dict("records")) == 5
    it = categories[categories["Category"] == "IT"].iloc[0]
    assert it["Correctness"] == "100.0%"
    assert it["Correctness judged"] == 1
    assert it["Groundedness"] == "Not judged"
    assert it["Groundedness judged"] == 0
