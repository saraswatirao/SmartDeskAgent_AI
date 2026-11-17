"""Current-conversation overview using owner-authorized service operations."""

import sqlite3
from html import escape
from typing import Any

import streamlit as st

from smartdesk.app.service import ApplicationService


def routing_labels(summary: dict[str, Any]) -> tuple[str, str, str]:
    intent = summary["intent"]
    intent_label = {
        "knowledge_base_question": "Knowledge question",
        "personal_request": "Personal request",
        "status_check": "Ticket status",
        "small_talk": "Greeting or small talk",
        "out_of_scope": "Out of scope",
        "unclear": "Clarification needed",
    }.get(intent, str(intent).replace("_", " ").capitalize())
    handler = {
        "it": "IT specialist",
        "hr": "HR specialist",
        "mixed": "IT and HR specialists",
        "safety": "Safety response",
    }.get(summary["agent"])
    if handler is None:
        handler = (
            "Ticket lookup"
            if intent == "status_check"
            else "Ticket workflow"
            if intent
            in {"ticket_request", "draft_edit", "draft_cancel", "draft_confirm", "email_provided"}
            else "Knowledge answering"
            if intent in {"knowledge_base_question", "personal_request"}
            else "Direct response"
        )
    result = summary["ticket_action"]
    if result:
        result = result.replace("_", " ").capitalize()
    elif summary["coverage"] == "answered":
        result = "Answer with sources" if summary["has_sources"] else "Answered"
    elif summary["coverage"] == "partially_answered":
        result = "Partial answer" + (" and support offer" if summary["support_offered"] else "")
    elif summary["coverage"] == "unanswered":
        result = "Information gap" + (" and support offer" if summary["support_offered"] else "")
    elif summary["result"] == "clarification":
        result = "Asked for clarification"
    else:
        result = "Response provided"
    return intent_label, handler, result


def session_info(service: ApplicationService, session_id: str) -> None:
    hidden = st.session_state.get("sd-hidden-navigation-turns", {}).get(session_id, set())
    summary = service.session_summary(session_id, hidden_navigation=hidden)
    view = service.session_view(session_id)
    st.subheader("Your Session")
    st.write("Details for your currently open conversation.")
    with st.container(border=True):
        account, conversation = st.columns(2)
        account.caption("Signed-in email")
        account.text(summary["email"] or "Not provided")
        conversation.caption("Conversation ID")
        conversation.text(session_id)
    activity, draft, feedback = st.columns(3)
    with activity, st.container(border=True):
        st.subheader("Conversation")
        st.write(f"Your messages: **{summary['employee_messages']}**")
        st.write(f"Assistant replies: **{summary['assistant_replies']}**")
    with draft, st.container(border=True):
        st.subheader("Ticket draft")
        if view.draft:
            st.write("**Awaiting your confirmation**")
            st.write(view.draft.title)
            st.caption(f"Category: {view.draft.category}")
        elif view.pending:
            st.write("**Awaiting more details**")
        else:
            st.write("**No open draft**")
            st.caption("Nothing awaiting confirmation.")
    with feedback, st.container(border=True):
        st.subheader("Feedback")
        try:
            rated = sum(
                service.answer_rating(session_id, i) is not None
                for i, turn in enumerate(service.history(session_id))
                if turn.role == "assistant"
            )
            submitted = bool(service.conversation_feedback(session_id))
            st.write(f"Rated answers: **{rated}**")
            st.write(f"Conversation comment: **{'Submitted' if submitted else 'Not submitted'}**")
        except (OSError, sqlite3.Error):
            st.caption("Feedback status is currently unavailable.")
    with st.container(border=True):
        st.subheader("Latest Routing Decision")
        st.caption("The path taken by your latest question or substantive request.")
        if not summary["latest_request"]:
            st.info("No routing activity yet.")
        else:
            st.caption("Latest question")
            st.text(summary["latest_request"])
            if not summary["intent"]:
                st.info("Routing details are unavailable for this development-mode response.")
            else:
                intent, handler, result = routing_labels(summary)
                nodes = ["Request", intent, handler, result]
                chart = '<span class="sd-route-arrow" aria-hidden="true">→</span>'.join(
                    f'<div class="sd-route-node">{escape(node)}</div>' for node in nodes
                )
                st.html(f'<div class="sd-session-route">{chart}</div>')
                st.write(f"Handled by {handler.lower()}. Result: {result.lower()}.")
    st.caption("Updates with the current conversation, including a resumed chat.")
