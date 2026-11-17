"""Display runtime tracing configuration without making external requests."""

import streamlit as st

from smartdesk.config import load_settings
from smartdesk.observability import tracing


def activity_monitor(session_id: str) -> None:
    settings = load_settings(check_provider=False)
    active = tracing.enabled()
    st.subheader("Activity Monitor")
    st.write("Inspect tracing for the current conversation.")
    with st.container(border=True):
        st.subheader("Tracing status")
        if active:
            st.success("LangSmith tracing enabled")
            st.write("LangSmith records application requests using the configured tracing options.")
        elif settings.langsmith_tracing:
            st.warning("LangSmith tracing is unavailable")
            st.write("Tracing is configured but is not active in this running application.")
        else:
            st.info("LangSmith tracing disabled")
    project, conversation = st.columns(2)
    with project, st.container(border=True):
        st.subheader("Tracing project")
        st.caption("Project")
        st.text(tracing.project() or settings.langsmith_project)
        st.caption("Data captured")
        if tracing.content_enabled():
            st.write("Questions, answers, and workflow metadata")
            st.caption(
                "Emails and configured API secrets are masked. Sensitive disclosures are excluded."
            )
        else:
            st.write("Workflow metadata")
            st.caption(
                "Message text, employee emails, and ticket descriptions are excluded from tracing."
            )
    with conversation, st.container(border=True):
        st.subheader("Current conversation")
        st.caption("Conversation ID")
        st.text(session_id)
        st.caption("Trace filter")
        st.code(f'thread_id = "{session_id}"', language=None)
        st.write(
            "In LangSmith, filter trace metadata by this thread_id to locate this conversation."
        )
    with st.container(border=True):
        st.subheader("Explore detailed traces")
        st.write("Review workflow execution and errors in the LangSmith dashboard.")
        st.link_button(
            "Open LangSmith", "https://smith.langchain.com", icon=":material/open_in_new:"
        )
        st.caption(
            "Opens an external website. A LangSmith account with project access is required."
        )
