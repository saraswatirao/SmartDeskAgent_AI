"""Stage comparisons, confidence gating, checkpointing and UI without paid calls."""

from types import SimpleNamespace as NS
from typing import Any, cast

import pytest
from streamlit.testing.v1 import AppTest

from smartdesk.evaluation import retrieval_run as evaluation
from smartdesk.evaluation.guard import require_approved
from smartdesk.evaluation.routing_run import RoutingRuns
from smartdesk.kb.chunking import Chunk
from smartdesk.retrieval.index import Retriever
from smartdesk.retrieval.vector_store import ScoredChunk


def hit(ident, cosine=0.8, rank: float | None = 1):
    return ScoredChunk(cast(Chunk, NS(chunk_id=ident, text="Company policy")), cosine, rank)


def settings():
    return NS(
        retrieval_mode="hybrid",
        rerank=True,
        rerank_provider="bge",
        embedding_model="test",
        retrieval_min_score=0.35,
        sparse_backend="qdrant",
        langsmith_api_key=None,
    )


def test_live_pipeline_equivalence_embedding_shared_and_no_store_close():
    calls = []
    hits = [hit("IT-01#a", 0.9, None), hit("IT-01#b", 0.85, None)]
    store: Any = NS(search=lambda *a, **kw: hits, sparse_search=lambda *a: [(hits[1].chunk, 1.0)])
    reranker: Any = NS(
        rerank=lambda query, pool: [ScoredChunk(h.chunk, h.score, i) for i, h in enumerate(pool)][
            ::-1
        ]
    )
    retriever = Retriever(
        store,
        cast(Any, NS(embed=lambda texts: calls.append(texts) or [[1.0]])),
        cast(Any, NS(chunk_count=2)),
        2,
        mode="hybrid",
        reranker=reranker,
        passage_order="rank",
    )
    retriever._sparse_backend = "qdrant"
    stages = retriever.evaluation_stages("reset")
    assert calls == [["reset"]]
    live = retriever.search("reset")
    assert stages["Current pipeline"] == live
    assert stages["Reranking"] == live
    assert stages["BM25 search"][0].chunk.chunk_id == "IT-01#b"
    assert retriever._owns_store


def test_partial_credit_recall_and_errors_are_not_successes():
    hits = [{"id": "IT-01#a"}, {"id": "IT-01#b"}]
    assert evaluation.rank_scores(hits, ["IT-01#b", "IT-01#c"]) == {
        "Hit@1": 0,
        "Hit@3": 1,
        "Recall@3": 0.5,
        "MRR": 0.5,
    }
    rows = [
        dict(
            expected=["IT-01#b", "IT-01#c"],
            accepted=True,
            stages={"Current pipeline": hits},
            error=None,
        ),
        dict(expected=[], accepted=False, stages={}, error="TimeoutError"),
        dict(expected=[], accepted=False, stages={"Current pipeline": []}, error=None),
    ]
    summary = evaluation.headline(rows)
    assert summary["Retrieval success"] == pytest.approx(2 / 3)
    assert summary["Correct rejection rate"] == 0.5
    assert evaluation.averages(rows, "Current pipeline")["Recall@3"] == 0.5


def test_pinned_set_samples_supported_categories_and_gaps():
    require_approved(evaluation.DATASET, "publish")
    questions = evaluation.questions()
    assert len(questions) == 74
    first = questions[:10]
    assert any(not q.relevant for q in first)
    assert {"IT", "HR", "Onboarding", "Payroll"} <= {evaluation.category(q.relevant) for q in first}
    from smartdesk.kb.chunking import ChunkingConfig
    from smartdesk.retrieval.index import load_chunks

    _, chunks = load_chunks(
        evaluation.EVALUATION.parent / "knowledge-base/documents", ChunkingConfig()
    )
    assert {cid for q in questions for cid in q.relevant} <= {c.chunk_id for c in chunks}


def test_batch_checkpoint_duplicate_owner_isolation_and_stable_publish(tmp_path, monkeypatch):
    qs = [
        NS(id="a", query="policy", relevant=("IT-01#a",)),
        NS(id="b", query="unknown", relevant=()),
        NS(id="c", query="broken", relevant=("IT-01#a",)),
    ]
    monkeypatch.setattr(evaluation, "questions", lambda: qs)
    calls = []

    def search(query):
        calls.append(query)
        if query == "broken":
            raise TimeoutError()
        values = [hit("IT-01#a", 0.8 if query == "policy" else 0.1)]
        return {
            stage: values
            for stage in (
                "Dense search",
                "BM25 search",
                "Combined ranking",
                "Reranking",
                "Current pipeline",
            )
        }

    source = NS(prepare_evaluation=lambda: None, retrieval_evaluation=search)
    store = RoutingRuns(tmp_path / "runs.sqlite3")
    updates = []
    evaluation.run_batch(
        store,
        "a" * 32,
        "employee",
        source,
        settings(),
        3,
        lambda done, total: updates.append((done, total)),
    )
    evaluation.run_batch(store, "a" * 32, "employee", source, settings(), 3, lambda *a: None)
    assert calls == ["policy", "unknown", "broken"]
    assert updates == [(1, 3), (2, 3), (3, 3)]
    assert store.list_for("other") == []
    saved = store.list_for("employee")[0]
    assert saved["status"] == "partial"
    assert evaluation.headline(saved["results"])["Retrieval success"] == pytest.approx(2 / 3)
    first = evaluation.bundle_for(saved)
    assert first == evaluation.bundle_for(saved)
    assert first.dataset_name == "smartdesk-eval-retrieval"
    assert len(first.experiments[0]["runs"]) == 3


def test_ui_no_paid_work_without_consent(tmp_path, monkeypatch):
    from smartdesk.ui import retrieval_checks as ui

    monkeypatch.setattr(ui, "ROOT", tmp_path)
    monkeypatch.setattr(ui, "load_settings", lambda **kw: settings())
    app = AppTest.from_string("""
from types import SimpleNamespace
from smartdesk.ui.retrieval_checks import retrieval_checks
service = SimpleNamespace(session_view=lambda sid: SimpleNamespace(email="employee"))
service.prepare_evaluation = lambda: None
service.retrieval_evaluation = lambda query: {"Current pipeline": [], "Dense search": []}
retrieval_checks(service, "session")
""")
    app.run()
    assert not app.exception
    assert app.button(key="sd-retrieval-run").disabled
    assert app.selectbox(key="sd-retrieval-batch").options == [
        "10 questions",
        "25 questions",
        "50 questions",
        "All questions",
    ]
    app.checkbox(key="sd-retrieval-consent").check().run()
    app.button(key="sd-retrieval-run").click().run()
    assert not app.exception
    assert len(app.metric) == 4
    tables = [t.value for t in app.dataframe]
    category_table = next(t for t in tables if "Category" in t.columns)
    assert sum(row["Questions"] for row in category_table.to_dict("records")) == 10
    assert app.selectbox(key="sd-retrieval-result").options[0].startswith("Retrieval-")


def test_upload_failure_retry_retains_results_without_retrieving(tmp_path, monkeypatch):
    from datetime import UTC, datetime

    store = RoutingRuns(tmp_path / "runs.sqlite3")
    token = "b" * 32
    store.start(
        token,
        "employee",
        {
            "status": "completed",
            "total": 1,
            "dataset_sha256": evaluation.text_sha256(evaluation.DATASET),
            "configuration": {},
            "results": [
                dict(
                    id="a",
                    question="unknown",
                    expected=[],
                    category="Unsupported",
                    stages={"Current pipeline": []},
                    accepted=False,
                    error=None,
                    latency_ms=10,
                )
            ],
        },
    )
    counters = []
    monkeypatch.setattr(evaluation, "publish_bundle", lambda *a, **kw: counters.append("publish"))
    failures = [True]

    def verify(*a):
        if failures[0]:
            raise RuntimeError("Not yet uploaded")

    monkeypatch.setattr(evaluation, "verify_answer_upload", verify)
    project = NS(
        id="project", name="experiment", url="https://smith.langchain.com/experiment", metadata={}
    )
    client = NS(
        flush=lambda: None,
        read_project=lambda **kw: project,
        read_dataset=lambda **kw: NS(id="dataset"),
        list_examples=lambda **kw: [NS(modified_at=None, created_at=datetime.now(UTC))],
        update_project=lambda *a, **kw: None,
        create_feedback=lambda *a, **kw: None,
    )
    monkeypatch.setattr(evaluation, "Client", lambda **kw: client)
    config = settings()
    config.langsmith_endpoint = "test"
    config.langsmith_project = "application"
    config.langsmith_api_key = NS(get_secret_value=lambda: "test")
    evaluation.sync_runs(store, "employee", config)
    assert store.list_for("employee")[0]["langsmith_sync"] == "failed"
    evaluation.sync_runs(store, "employee", config)
    assert counters == ["publish"]
    failures[0] = False
    evaluation.sync_runs(store, "employee", config, retry_id=token)
    saved = store.list_for("employee")[0]
    assert saved["langsmith_sync"] == "published"
    assert saved["langsmith_url"] == project.url
    assert len(saved["results"]) == 1
    evaluation.sync_runs(store, "employee", config)
    assert counters == ["publish", "publish"]
