"""Explicit answer-generation, judging, and publishing controls."""

import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import streamlit as st

from smartdesk.app.service import ApplicationService
from smartdesk.config import load_settings
from smartdesk.evaluation.answer_run import (
    DATASETS,
    ROOT,
    approved_cases,
    job_active,
    job_error,
    launch_job,
    run_answer_evaluation,
    sync_answer_runs,
)
from smartdesk.evaluation.guard import text_sha256
from smartdesk.evaluation.routing_run import RoutingRuns


def answer_quality(service: ApplicationService, session_id: str) -> None:
    st.subheader("Answer Quality")
    st.write(
        "Check whether answers are correct, grounded in company documents, "
        "and honest about missing information."
    )
    owner = service.session_view(session_id).email or f"local:{session_id}"
    settings = load_settings(check_provider=False)
    store = RoutingRuns(ROOT / "var/evaluation/answers.sqlite3")
    with st.container(border=True):
        st.subheader("Start an answer evaluation")
        dataset = next(
            key for key, path in DATASETS.items() if path.name == "answer-quality-60.yaml"
        )
        path = DATASETS[dataset]
        try:
            cases = approved_cases(path)
        except Exception:
            st.error("The approved answer dataset couldn't be loaded.")
            return
        counts = sorted({min(10, len(cases)), min(25, len(cases)), min(50, len(cases)), len(cases)})
        size = st.selectbox(
            "Questions to test",
            counts,
            index=len(counts) - 1,
            format_func=lambda count: f"{count} questions",
            key="sd-answer-size",
        )
        st.write(
            f"This will test {size} questions using "
            f"{settings.chat_model or 'the configured model'}. API charges apply."
        )
        # Preserve existing safety limits without exposing technical controls in the page.
        max_cost = float(st.session_state.get("sd-answer-cost", 0.50))
        max_calls = int(st.session_state.get("sd-answer-calls", max(120, size * 10)))
        signature = (
            owner,
            dataset,
            size,
            settings.chat_model,
            settings.embedding_model,
            settings.retrieval_mode,
            settings.rerank,
            settings.sparse_backend,
            settings.rerank_provider,
            settings.retrieval_passage_order,
            max_cost,
            max_calls,
            "automatic-generation-judging-v1",
            text_sha256(path),
        )
        if st.session_state.get("sd-answer-signature") != signature:
            st.session_state["sd-answer-signature"] = signature
            st.session_state["sd-answer-token"] = uuid.uuid4().hex
            st.session_state["sd-answer-consent"] = False
        token = st.session_state["sd-answer-token"]
        existing = store.list_for(owner)
        started = job_active(owner, token) or any(r["id"] == token for r in existing)
        consent = st.checkbox(
            "I approve API calls for answer generation and model judging", key="sd-answer-consent"
        )
        if st.button(
            "Run answer evaluation",
            key="sd-answer-run",
            type="primary",
            disabled=not consent or started or settings.llm_provider != "openai",
        ):
            launch_job(
                owner,
                token,
                "generation",
                lambda: run_answer_evaluation(
                    store,
                    token,
                    owner,
                    service,
                    settings,
                    path,
                    size,
                    int(max_calls),
                    float(max_cost),
                ),
            )
            st.session_state["sd-answer-preferred-run"] = token
            st.rerun()
        if started and st.button("Prepare another answer run", key="sd-answer-another"):
            st.session_state.pop("sd-answer-signature", None)
            st.rerun()
        answer_progress(store, owner, token, size)
    answer_results(store, owner, settings)


@st.fragment(run_every=2)
def answer_progress(store, owner, token, total):
    run = next((r for r in store.list_for(owner) if r["id"] == token), None)
    if run is None and not job_active(owner, token):
        return
    done = len(run["results"]) if run else 0
    total = run["total"] if run else total
    st.progress(done / total if total else 0, text=f"{done} of {total} questions completed")
    if run and run.get("automatic_evaluation"):
        stage = run.get("pipeline_status")
        if stage == "uploading":
            st.caption("Uploading answers and judging scores to LangSmith...")
        elif stage == "completed":
            st.success("Evaluation and model judging completed. Results uploaded to LangSmith.")
        elif stage in {"partial", "needs_attention", "upload_pending", "generation_incomplete"}:
            st.warning("Evaluation needs attention. Saved results and status are available below.")


@st.fragment(run_every=2)
def answer_results(store, owner, settings):
    st.subheader("Saved results")
    sync_answer_runs(store, owner, settings)
    runs = store.list_for(owner)
    pending = st.session_state.get("sd-answer-preferred-run")
    if pending and job_active(owner, pending):
        st.info("Answer evaluation is running in the background. Results refresh automatically.")
    elif pending and job_error(owner, pending):
        st.error("Evaluation couldn't start. Check the KB index and model configuration.")
    if not runs:
        st.info("No answer runs yet. Choose the question count and start an evaluation above.")
        with st.expander("Historical report Â· 05 Nov 2026"):
            st.caption("Historical results; preliminary, uncalibrated judges. Not a current run.")
            report = ROOT / "evaluation/reports/rag-eval-2-run-1.md"
            if report.is_file():
                st.markdown(report.read_text(encoding="utf-8"))
        return
    by_id = {r["id"]: r for r in runs}
    preferred = st.session_state.get("sd-answer-preferred-run")
    if preferred in by_id:
        st.session_state["sd-answer-result-id"] = preferred
        st.session_state.pop("sd-answer-preferred-run", None)

    def run_label(rid):
        saved = by_id[rid]
        created = datetime.fromisoformat(saved["created"])
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        date = created.astimezone(ZoneInfo("America/Los_Angeles")).strftime("%d %b %Y- %I:%M %p %Z")
        return f"Answer Quality-{date}"

    selected = st.selectbox(
        "Saved answer run",
        list(by_id),
        format_func=run_label,
        key="sd-answer-result-id",
    )
    if selected is None:
        return
    run = by_id[selected]
    active = job_active(owner, selected)
    judging = job_active(owner, selected, "judging")
    if not active and run["status"] != "completed":
        st.warning(
            f"Partial or interrupted run: {len(run['results'])}/{run['total']} questions saved. "
            + str(run.get("stop_reason", run.get("error", "Not automatically resumed.")))
        )
    if job_error(owner, selected):
        st.error(
            "Evaluation stopped. Saved answers are retained; check the model and KB configuration."
        )
    if run.get("langsmith_url"):
        st.link_button(
            "Open experiment in LangSmith", run["langsmith_url"], icon=":material/open_in_new:"
        )
    rows = run["results"]
    a, b, c, d = st.columns(4)
    for column, judge, title in (
        (a, "factual_correctness", "Correctness"),
        (b, "groundedness", "Groundedness"),
    ):
        applicable = [
            j
            for j in run["judges"]
            if j["judge"] == judge and j["score"] is not None and not j.get("error")
        ]
        column.metric(
            title,
            f"{sum(j['score'] == 1 for j in applicable)} / {len(applicable)}"
            if applicable
            else "Not judged",
        )
    for column, metric, title in (
        (c, "citation_valid", "Citation validity"),
        (d, "escalation_correct", "Escalation accuracy"),
    ):
        scores = [r["scores"][metric] for r in rows if r["scores"].get(metric) is not None]
        column.metric(
            title, f"{sum(s == 1 for s in scores)} / {len(scores)}" if scores else "Not applicable"
        )
    with st.container(border=True):
        st.subheader("Model judging")
        names = {
            "factual_correctness": "Correctness",
            "groundedness": "Groundedness",
            "answer_relevance": "Relevance",
        }
        table = [
            {
                "Case": j["case_id"],
                "Check": names.get(j["judge"], j["judge"]),
                "Result": j.get("verdict"),
                "Score": j.get("score"),
                "Reason": j.get("reason"),
                "Error": j.get("error"),
            }
            for j in run["judges"]
        ]
        st.dataframe(
            {
                key: [row[key] for row in table]
                for key in ("Case", "Check", "Result", "Score", "Reason", "Error")
            },
            hide_index=True,
            width="stretch",
        )
    if rows:
        cases = approved_cases(
            DATASETS[next(k for k, v in DATASETS.items() if v.name == run["dataset"])]
        )
        questions = {c.id: c.query for c in cases}
        st.dataframe(
            [
                {
                    "Case": r["case_id"],
                    "Question": questions.get(r["case_id"], ""),
                    "Answer": r["reply_text"],
                    "Result": r["label"],
                    "Error": r["error"],
                    "Coverage": r["coverage"],
                }
                for r in rows
            ],
            hide_index=True,
            width="stretch",
        )
        st.subheader("Answer Quality by Category")
        categories = {}
        labels = {"HR": "HR", "IT": "IT", "ON": "Onboarding", "PAY": "Payroll"}
        for case in cases:
            domains = {labels[p] for chunk in case.relevant if (p := chunk.split("-")[0]) in labels}
            categories[case.id] = (
                next(iter(domains))
                if len(domains) == 1
                else "Mixed"
                if domains
                else case.group.replace("_", " ").capitalize()
            )
        grouped = {}
        for row in rows:
            grouped.setdefault(categories.get(row["case_id"], "Other"), set()).add(row["case_id"])
        summary = []
        for category, ids in sorted(grouped.items()):
            item = {"Category": category, "Questions": len(ids)}
            for title, judge in (
                ("Correctness", "factual_correctness"),
                ("Groundedness", "groundedness"),
            ):
                scores = [
                    j["score"]
                    for j in run["judges"]
                    if j["case_id"] in ids
                    and j["judge"] == judge
                    and j.get("score") is not None
                    and not j.get("error")
                ]
                item[title] = f"{sum(scores) / len(scores):.1%}" if scores else "Not judged"
                item[f"{title} judged"] = len(scores)
            summary.append(item)
        st.dataframe(summary, hide_index=True, width="stretch")
    with st.expander("Full run report"):
        st.json(run)
    if run.get("langsmith_sync") == "failed":
        st.warning("LangSmith upload failed. Your results are saved locally.")
        if st.button(
            "Retry LangSmith upload", key=f"answer-publish-{run['id']}", disabled=active or judging
        ):
            sync_answer_runs(store, owner, settings, retry_id=run["id"])
            st.rerun(scope="fragment")
    elif settings.langsmith_api_key is None:
        st.info("Configure LangSmith to sync saved results and open experiments directly.")
