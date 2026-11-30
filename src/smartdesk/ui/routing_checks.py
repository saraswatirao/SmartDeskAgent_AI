"""Explicitly launched routing evaluation and local run history."""

import sqlite3
import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import streamlit as st

from smartdesk.app.factory import build_llm
from smartdesk.config import load_settings
from smartdesk.evaluation.guard import DatasetRefused, text_sha256
from smartdesk.evaluation.routing_metrics import routing_breakdowns
from smartdesk.evaluation.routing_publish import sync_routing_runs
from smartdesk.evaluation.routing_run import DATASET, ROOT, RoutingRuns, load_cases, run_batch


def routing_checks(owner: str) -> None:
    st.subheader("Routing Checks")
    st.write("Check whether SmartDesk sends each question to the right team or action.")
    try:
        cases = load_cases()
        settings = load_settings(check_provider=False)
        store = RoutingRuns(ROOT / "var/evaluation/routing.sqlite3")
    except (OSError, ValueError, DatasetRefused, sqlite3.Error):
        st.error("The routing dataset or saved results couldn't be loaded.")
        return
    with st.container(border=True):
        st.subheader("Start a routing evaluation")
        size = st.selectbox(
            "Questions to test",
            [25, 50, len(cases)],
            format_func=lambda count: f"{count} questions",
            key="sd-routing-batch",
        )
        st.write(
            f"This will test {size} questions using "
            f"{settings.chat_model or 'the configured model'}. API charges apply."
        )
        signature = (
            owner,
            size,
            settings.chat_model,
            settings.fallback_model,
            settings.llm_max_retries,
            text_sha256(DATASET),
        )
        if st.session_state.get("sd-routing-plan") != signature:
            st.session_state["sd-routing-plan"] = signature
            st.session_state["sd-routing-run"] = uuid.uuid4().hex
            st.session_state["sd-routing-consent"] = False
        token = st.session_state["sd-routing-run"]
        saved = store.list_for(owner)
        already_started = any(run["id"] == token for run in saved)
        attempts = size * (settings.llm_max_retries + 1) * (2 if settings.fallback_model else 1)
        consent = st.checkbox("I approve API calls for this evaluation", key="sd-routing-consent")
        live = settings.llm_provider == "openai"
        if not live:
            st.info("Configure the OpenAI provider to run a live evaluation.")
        if st.button(
            "Run evaluation",
            key="sd-routing-execute",
            type="primary",
            disabled=not consent or not live or already_started,
        ):
            progress = st.progress(0, text=f"0 of {size} questions completed")

            def update(done: int, total: int) -> None:
                progress.progress(done / total, text=f"{done} of {total} questions completed")

            run_batch(
                store,
                token,
                owner,
                cases[:size],
                settings.chat_model or "",
                lambda: build_llm(settings),
                update,
            )
            st.rerun()
        if already_started:
            st.caption(
                "This run has already started. Saved partial results are retained if interrupted."
            )
            if st.button("Prepare another run", key="sd-routing-another"):
                st.session_state.pop("sd-routing-plan", None)
                st.rerun()
        with st.expander("Run details"):
            st.write(
                f"Planned: {size} routing requests. Retries and fallback may add calls, "
                f"up to {attempts} attempts under the configured retry policy."
            )
            st.caption(
                "Measures intent and domain selection; specialist execution is not tested. "
                "No embeddings or answer-generation calls are made. "
                "Dollar cost is not estimated here; the configured model's API pricing applies."
            )
    st.subheader("Saved results")
    sync_routing_runs(store, owner, settings)
    runs = store.list_for(owner)
    if not runs:
        st.info("No routing runs yet. Choose a batch, approve the model calls, and press Run.")
        return

    def run_label(index):
        created = datetime.fromisoformat(runs[index]["created"])
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        date = created.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%d %b %Y- %I:%M %p %Z")
        return f"Routing-{date}"

    selected = st.selectbox(
        "Evaluation run",
        range(len(runs)),
        format_func=run_label,
        key="sd-routing-result",
    )
    run = runs[selected]
    if run.get("langsmith_url", "").startswith("https://smith.langchain.com/"):
        st.link_button(
            "Open experiment in LangSmith", run["langsmith_url"], icon=":material/open_in_new:"
        )
    if run.get("langsmith_sync") == "failed":
        st.warning("LangSmith upload failed. Your results are saved locally.")
        if st.button("Retry LangSmith upload", key=f"routing-sync-{run['id']}"):
            sync_routing_runs(store, owner, settings, retry_id=run["id"])
            st.rerun()
    elif settings.langsmith_api_key is None:
        st.info("Configure LangSmith to sync saved results and open experiments directly.")
    rows = run["results"]
    st.caption(f"Recorded model: {run['model']} · Completed {len(rows)}/{run['total']} cases")
    if run["status"] != "completed":
        st.warning(
            "Partial run. Unfinished cases are not scored. A running label may indicate an "
            "interrupted browser/server request; this page does not restart it automatically."
        )
    if rows:
        a, b, c, d = st.columns(4)
        a.metric("Intent accuracy", f"{sum(r['intent_correct'] for r in rows)} / {len(rows)}")
        domains = [r for r in rows if r["expected_domain"] in {"it", "hr", "mixed"}]
        b.metric(
            "Domain selection", f"{sum(r['domain_correct'] for r in domains)} / {len(domains)}"
        )
        c.metric("Incorrect or failed", sum(not r["intent_correct"] for r in rows))
        d.metric("API/model errors", sum("error" in r for r in rows))
        with st.expander("Question-by-question results"):
            st.dataframe(rows, hide_index=True, width="stretch")
        agents, categories = routing_breakdowns(rows)
        agent_column, category_column = st.columns(2)
        with agent_column:
            st.subheader("Agent Routing Scores")
            st.dataframe(agents, hide_index=True, width="stretch")
        with category_column:
            st.subheader("Request Type Routing Scores")
            st.dataframe(categories, hide_index=True, width="stretch")
    with st.expander("Run report and provenance"):
        st.json({k: v for k, v in run.items() if k != "results"})
    if not run.get("langsmith_url"):
        st.caption("Results are saved locally until LangSmith sync succeeds.")
