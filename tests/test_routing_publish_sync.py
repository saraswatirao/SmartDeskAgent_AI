"""LangSmith sync uses saved predictions; every external operation is mocked."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from pydantic import SecretStr

from smartdesk.config import Settings
from smartdesk.evaluation import routing_publish
from smartdesk.evaluation.routing_run import RoutingRuns


def test_sync_is_owner_scoped_retryable_and_skips_published(tmp_path, monkeypatch):
    store = RoutingRuns(tmp_path / "runs.sqlite3")
    token = uuid4().hex
    payload = dict(status="completed", results=[{"saved": True}])
    store.start(token, "owner", payload)
    store.start(uuid4().hex, "other", payload)
    settings = Settings(llm_provider="offline", langsmith_api_key=SecretStr("fake-key"))
    attempts = []
    now = datetime.now(UTC)

    class Client:
        def __init__(self, **kwargs):
            pass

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
            assert kwargs["metadata"]["dataset_version"] == now.isoformat()

    def publish(*args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise ConnectionError("mock failure")

    monkeypatch.setattr(routing_publish, "publish_summary", lambda *a: None)
    monkeypatch.setattr(routing_publish, "routing_summary", lambda rows: {"saved": 1})
    monkeypatch.setattr(routing_publish, "Client", Client)
    monkeypatch.setattr(routing_publish, "require_approved", lambda *args: None)
    monkeypatch.setattr(
        routing_publish,
        "build_routing_bundle",
        lambda run: SimpleNamespace(dataset_name="synthetic", experiments=[{"name": "experiment"}]),
    )
    monkeypatch.setattr(routing_publish, "publish_bundle", publish)
    routing_publish.sync_routing_runs(store, "owner", settings)
    assert store.list_for("owner")[0]["langsmith_sync"] == "failed"
    routing_publish.sync_routing_runs(store, "owner", settings)
    assert len(attempts) == 1
    routing_publish.sync_routing_runs(store, "owner", settings, retry_id=token)
    assert store.list_for("owner")[0]["langsmith_url"].startswith("https://smith.langchain.com/")
    routing_publish.sync_routing_runs(store, "owner", settings)
    assert len(attempts) == 2
    assert "langsmith_sync" not in store.list_for("other")[0]
