"""Live retrieval checks using the application's open index, never answer generation."""

import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import streamlit as st

from smartdesk.config import load_settings
from smartdesk.evaluation.retrieval_run import averages, headline, questions, run_batch, sync_runs
from smartdesk.evaluation.routing_run import ROOT, RoutingRuns


def percentage(value):
    return f"{value:.1%}" if value is not None else "N/A"


def retrieval_checks(service, session_id):
    st.subheader("Retrieval Checks")
    st.write(
        "Check whether SmartDesk finds the right company passages and rejects questions "
        "without supporting information."
    )
    owner = service.session_view(session_id).email or f"local:{session_id}"
    settings = load_settings(check_provider=False)
    store = RoutingRuns(ROOT / "var/evaluation/retrieval.sqlite3")
    try:
        available = questions()
    except Exception:
        st.error("The approved retrieval questions couldn't be loaded.")
        return
    with st.container(border=True):
        st.subheader("Start a retrieval evaluation")
        size = st.selectbox(
            "Questions to test",
            [10, 25, 50, len(available)],
            format_func=lambda n: "All questions" if n == len(available) else f"{n} questions",
            key="sd-retrieval-batch",
        )
        pipeline = (
            "Dense + BM25 → Fusion" if settings.retrieval_mode == "hybrid" else "Dense search"
        )
        if settings.rerank:
            pipeline += f" → {settings.rerank_provider.upper()} reranking"
        st.write(pipeline)
        message = f"This will test {size} questions using the current retrieval pipeline. "
        message += "Embedding API charges apply."
        if settings.rerank and settings.rerank_provider == "llm":
            message += " Model reranking API charges also apply."
        st.write(message)
        signature = (
            owner,
            size,
            settings.retrieval_mode,
            settings.rerank,
            settings.rerank_provider,
            settings.embedding_model,
            settings.retrieval_min_score,
        )
        if st.session_state.get("sd-retrieval-plan") != signature:
            st.session_state["sd-retrieval-plan"] = signature
            st.session_state["sd-retrieval-token"] = uuid.uuid4().hex
            st.session_state["sd-retrieval-consent"] = False
        token = st.session_state["sd-retrieval-token"]
        started = any(r["id"] == token for r in store.list_for(owner))
        consent = st.checkbox("I approve API calls for this evaluation", key="sd-retrieval-consent")
        if st.button(
            "Run retrieval evaluation",
            key="sd-retrieval-run",
            type="primary",
            disabled=not consent or started,
        ):
            progress = st.progress(0, text=f"0 of {size} questions completed")
            run_batch(
                store,
                token,
                owner,
                service,
                settings,
                size,
                lambda done, total: progress.progress(
                    done / total, text=f"{done} of {total} questions completed"
                ),
            )
            sync_runs(store, owner, settings)
            st.rerun()
        if started and st.button("Prepare another retrieval run", key="sd-retrieval-another"):
            st.session_state.pop("sd-retrieval-plan", None)
            st.rerun()
    st.subheader("Saved results")
    sync_runs(store, owner, settings)
    runs = store.list_for(owner)
    if not runs:
        st.info("No retrieval runs yet.")
        return

    def label(index):
        created = datetime.fromisoformat(runs[index]["created"]).replace(tzinfo=UTC)
        date = created.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%d %b %Y- %I:%M %p %Z")
        return f"Retrieval-{date}"

    selected = st.selectbox(
        "Saved retrieval run", range(len(runs)), format_func=label, key="sd-retrieval-result"
    )
    run = runs[selected]
    if run.get("langsmith_url"):
        st.link_button(
            "Open experiment in LangSmith", run["langsmith_url"], icon=":material/open_in_new:"
        )
    if run.get("langsmith_sync") == "failed":
        st.warning("LangSmith upload failed. Your results are saved locally.")
        if st.button("Retry LangSmith upload", key="sd-retrieval-retry"):
            sync_runs(store, owner, settings, retry_id=run["id"])
            st.rerun()
    rows = run["results"]
    if run["status"] != "completed":
        st.warning(f"Partial or interrupted run: {len(rows)}/{run['total']} questions saved.")
    for column, (name, value) in zip(st.columns(4), headline(rows).items(), strict=True):
        column.metric(name, percentage(value))
    if rows:
        st.subheader("Retrieval Stage Scores")
        stages = [
            s
            for s in ("Dense search", "BM25 search", "Combined ranking", "Reranking")
            if any(s in r["stages"] for r in rows)
        ]
        st.dataframe(
            [
                {
                    "Stage": stage,
                    **{
                        k: f"{v:.3f}" if k == "MRR" and v is not None else percentage(v)
                        for k, v in averages(rows, stage).items()
                    },
                }
                for stage in stages
            ],
            hide_index=True,
            width="stretch",
        )
        st.subheader("Question-by-question results")
        table = []
        for row in rows:
            hits = row["stages"].get("Current pipeline", [])
            table.append(
                {
                    "Question": row["question"],
                    "Expected source": ", ".join(row["expected"]),
                    "Top retrieved source": hits[0]["id"] if hits else "None",
                    "Relevant result found": bool(set(row["expected"]) & {h["id"] for h in hits}),
                    "Decision": "Error"
                    if row["error"]
                    else "Accepted"
                    if row["accepted"]
                    else "Rejected",
                    "Time (s)": round(row["latency_ms"] / 1000, 2),
                }
            )
        st.dataframe(table, hide_index=True, width="stretch")
        for row in rows:
            with st.expander(f"{row['id']} · {row['question']}"):
                if row["error"]:
                    st.error(row["error"])
                for stage, hits in row["stages"].items():
                    st.markdown(f"**{stage}**")
                    st.dataframe(hits, hide_index=True, width="stretch")
        st.subheader("Retrieval Scores by Category")
        summary = []
        for category in sorted({r["category"] for r in rows}):
            group = [r for r in rows if r["category"] == category]
            scores = averages(group, "Current pipeline")
            summary.append(
                {
                    "Category": category,
                    "Questions": len(group),
                    "Hit@3": percentage(scores["Hit@3"]),
                    "Recall@3": percentage(scores["Recall@3"]),
                    "False rejection rate": percentage(headline(group)["False rejection rate"]),
                }
            )
        st.dataframe(summary, hide_index=True, width="stretch")
    with st.expander("Full run report"):
        st.json(run)
