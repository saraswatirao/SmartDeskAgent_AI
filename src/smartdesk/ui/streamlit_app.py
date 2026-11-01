"""SmartDesk chat UI (D-23).

The UI holds only UI state (the current Session ID). All conversation state is owned by the
Application Service, which is the only thing the UI calls.
"""

import logging

import streamlit as st

from smartdesk.app.factory import build_service
from smartdesk.app.service import ApplicationService
from smartdesk.config import ConfigurationError, load_settings
from smartdesk.conversation import Citation
from smartdesk.retrieval.index import IndexUnavailableError


@st.cache_resource
def get_service() -> ApplicationService:
    settings = load_settings()
    logging.basicConfig(level=settings.log_level, format="%(message)s")
    return build_service(settings)


def show_citations(citations: tuple[Citation, ...]) -> None:
    """Show the Knowledge Base sections an answer relies on (AC-A3, AC-J)."""
    if citations:
        sources = "; ".join(f"{c.title} > {c.section}" for c in citations)
        st.caption(f"Sources: {sources}")


def main() -> None:
    st.set_page_config(page_title="SmartDesk AI", page_icon=":speech_balloon:")
    st.title("SmartDesk AI")
    st.caption("NovaTech IT & HR help desk (fictional company)")

    try:
        service = get_service()
    except (ConfigurationError, IndexUnavailableError) as exc:
        st.error(str(exc))
        st.stop()

    if "session_id" not in st.session_state:
        st.session_state.session_id = service.start_session()

    if st.button("New conversation"):
        st.session_state.session_id = service.new_conversation(st.session_state.session_id)

    for turn in service.history(st.session_state.session_id):
        with st.chat_message("user" if turn.role == "employee" else "assistant"):
            st.markdown(turn.content)
            show_citations(turn.citations)

    if prompt := st.chat_input("Ask an IT or HR question"):
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"), st.spinner("SmartDesk is thinking..."):
            reply = service.send_message(st.session_state.session_id, prompt)
            st.markdown(reply.text)
            show_citations(reply.citations)


main()
