"""Routing batches use only mocked classifiers; no API or Jira calls."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smartdesk.evaluation.routing_run import RoutingRuns, load_cases, run_batch
from smartdesk.llm.fake import ScriptedLLM


def outputs(cases):
    return [
        dict(
            intent=c.expected_intent,
            domain=c.expected_domain,
            search_query=c.query,
            ticket_topic="none",
            sub_questions=[],
            sensitive=False,
        )
        for c in cases
    ]


def test_scoring_history_duplicates_and_ownership(tmp_path: Path) -> None:
    cases = load_cases()
    assert len(cases) == 66
    assert len({c.group for c in cases[:25]}) == 11
    batch = [next(c for c in cases if c.history), cases[0]]
    predictions = outputs(batch)
    predictions[1]["intent"] = "unclear"
    llm = ScriptedLLM(predictions)
    store = RoutingRuns(tmp_path / "routing.sqlite3")
    progress = []
    assert run_batch(
        store, "run1", "owner", batch, "fake", lambda: llm, lambda a, b: progress.append((a, b))
    )
    run = store.list_for("owner")[0]
    assert run["status"] == "completed"
    assert [r["intent_correct"] for r in run["results"]] == [True, False]
    assert progress == [(1, 2), (2, 2)]
    assert store.list_for("other") == []
    assert not run_batch(
        store, "run1", "owner", batch, "fake", lambda: pytest.fail("duplicate"), lambda a, b: None
    )
    assert len(store.list_for("owner")) == 1
    assert len(llm.calls[0]) == len(batch[0].history) + 1


def test_repeated_errors_stop_and_are_not_passes(tmp_path: Path) -> None:
    store = RoutingRuns(tmp_path / "routing.sqlite3")
    run_batch(
        store,
        "fail",
        "owner",
        load_cases()[:25],
        "fake",
        lambda: ScriptedLLM([]),
        lambda a, b: None,
    )
    run = store.list_for("owner")[0]
    assert run["status"] == "interrupted"
    assert len(run["results"]) == 3
    assert not any(r["intent_correct"] for r in run["results"])


def test_run_button_requires_consent_and_blocks_duplicate(tmp_path: Path, monkeypatch) -> None:
    from smartdesk.ui import routing_checks

    store = RoutingRuns(tmp_path / "routing.sqlite3")
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "openai")
    monkeypatch.setenv("SMARTDESK_CHAT_MODEL", "mock-model")
    monkeypatch.setattr(routing_checks, "RoutingRuns", lambda path: store)
    monkeypatch.setattr(routing_checks, "sync_routing_runs", lambda *a, **kw: None)
    calls = []

    def make_llm(settings):
        calls.append(1)
        return ScriptedLLM(outputs(load_cases()[:25]))

    monkeypatch.setattr(routing_checks, "build_llm", make_llm)
    at = AppTest.from_string(
        """
from smartdesk.ui.routing_checks import routing_checks
routing_checks("test-owner")
""",
        default_timeout=30,
    ).run()
    assert not at.exception
    assert at.button(key="sd-routing-execute").disabled
    assert not calls
    at.checkbox(key="sd-routing-consent").check().run()
    at.button(key="sd-routing-execute").click().run()
    assert not at.exception
    assert calls == [1]
    assert store.list_for("test-owner")[0]["status"] == "completed"
    assert len(store.list_for("test-owner")[0]["results"]) == 25
    assert at.button(key="sd-routing-execute").disabled
    at.run()
    assert calls == [1]
