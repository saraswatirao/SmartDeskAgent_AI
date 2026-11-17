"""Publish saved routing results without repeating classifier calls."""

from datetime import UTC, datetime

from langsmith import Client, tracing_context

from smartdesk.config import Settings
from smartdesk.evaluation.guard import require_approved
from smartdesk.evaluation.publish import publish_bundle
from smartdesk.evaluation.routing_metrics import publish_summary, routing_summary
from smartdesk.evaluation.routing_run import DATASET, RoutingRuns
from smartdesk.tools.publish_routing import build_routing_bundle


def sync_routing_runs(
    store: RoutingRuns, owner: str, settings: Settings, retry_id: str | None = None
) -> None:
    if settings.langsmith_api_key is None:
        return
    for run in store.list_for(owner):
        if (
            run.get("routing_metrics_version") == 2
            or not run["results"]
            or run["status"] == "running"
        ):
            continue
        if run.get("langsmith_sync") == "failed" and run["id"] != retry_id:
            continue
        try:
            require_approved(DATASET, "publish")
            bundle = build_routing_bundle(run)
            client = Client(
                api_key=settings.langsmith_api_key.get_secret_value(),
                api_url=settings.langsmith_endpoint,
            )
            with tracing_context(enabled=False):
                publish_bundle(bundle, client, application_project=settings.langsmith_project)
                client.flush()
                dataset = client.read_dataset(dataset_name=bundle.dataset_name)
                project = client.read_project(project_name=bundle.experiments[0]["name"])
                publish_summary(client, project, run)
                examples = list(client.list_examples(dataset_id=dataset.id))
                version = max(e.modified_at or e.created_at for e in examples).isoformat()
                client.update_project(
                    project.id,
                    metadata={
                        **project.metadata,
                        "dataset_version": version,
                        "dataset_splits": ["base"],
                    },
                    end_time=datetime.now(UTC),
                )
            run["summary_metrics"] = routing_summary(run["results"])
            run.update(
                langsmith_url=project.url, langsmith_sync="published", routing_metrics_version=2
            )
            run.pop("langsmith_error", None)
        except Exception as exc:
            run.update(langsmith_sync="failed", langsmith_error=type(exc).__name__)
        store.save(run["id"], owner, run)
