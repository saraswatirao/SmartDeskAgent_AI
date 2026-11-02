"""SmartDesk chat UI (D-23).

The UI holds only UI state (the current Session ID). All conversation state is owned by the
Application Service, which is the only thing the UI calls: it renders the history and the
`session_view` (offer buttons, the Ticket Draft card, the Employee's email). Buttons call
service actions; a browser refresh never repeats an action. Visual polish is ticket 35.
"""

import logging
import re
from typing import get_args

import streamlit as st

from smartdesk.app.factory import build_service
from smartdesk.app.service import ApplicationService, SessionView
from smartdesk.config import ConfigurationError, load_settings
from smartdesk.conversation import Citation
from smartdesk.drafting.models import MAX_DESCRIPTION_CHARS, MAX_TITLE_CHARS, TicketDraft
from smartdesk.retrieval.index import IndexUnavailableError
from smartdesk.ticketing.models import Category, Priority

CATEGORIES: list[Category] = list(get_args(Category))
PRIORITIES: list[Priority] = list(get_args(Priority))
MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~])")


def plain(text: str) -> str:
    """Show model- or Employee-written text literally, so it can't inject links or images."""
    return MARKDOWN_SPECIAL.sub(r"\\\1", text)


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


def show_offer_buttons(service: ApplicationService, session_id: str, turn: int) -> None:
    """Quick replies for the Escalation Offer on the latest turn only."""
    yes, no, _ = st.columns([2, 1, 3])
    if yes.button("Yes, create a ticket", key=f"accept-{turn}", type="primary"):
        with st.spinner("Starting your ticket draft..."):
            service.accept_offer(session_id)
        st.rerun()
    if no.button("No, thanks", key=f"decline-{turn}"):
        service.decline_offer(session_id)
        st.rerun()


def show_draft_card(service: ApplicationService, session_id: str, draft: TicketDraft) -> None:
    """The Ticket Draft card (AC-J3), bound to the draft's ID and version."""
    with st.container(border=True):
        st.markdown(f"**Ticket draft** · version {draft.version} · nothing has been sent yet")
        st.markdown(f"**Title:** {plain(draft.title)}")
        category = draft.category + (" (please check)" if draft.category_uncertain else "")
        st.markdown(f"**Category:** {category}  \n**Priority:** {draft.priority}")
        st.markdown(f"**Email:** {plain(draft.email)}")
        st.markdown("**Description:**")
        st.markdown(plain(draft.description))

        with st.expander("Edit draft"), st.form(key=f"edit-{draft.draft_id}-{draft.version}"):
            email = st.text_input("Email", value=draft.email)
            title = st.text_input("Title", value=draft.title, max_chars=MAX_TITLE_CHARS)
            description = st.text_area(
                "Description",
                value=draft.description,
                height=160,
                max_chars=MAX_DESCRIPTION_CHARS,
            )
            chosen_category = st.selectbox(
                "Category", CATEGORIES, index=CATEGORIES.index(draft.category)
            )
            chosen_priority = st.selectbox(
                "Priority", PRIORITIES, index=PRIORITIES.index(draft.priority)
            )
            if st.form_submit_button("Save changes"):
                service.edit_draft(
                    session_id,
                    draft.draft_id,
                    draft.version,
                    email=email,
                    title=title,
                    description=description,
                    category=chosen_category,
                    priority=chosen_priority,
                )
                st.rerun()

        confirm, cancel, _ = st.columns([2, 1, 3])
        confirm.button(
            "Confirm and create",
            key=f"confirm-{draft.draft_id}-{draft.version}",
            disabled=True,
            help="Creating the ticket arrives in the next update.",
        )
        if cancel.button("Cancel draft", key=f"cancel-{draft.draft_id}-{draft.version}"):
            service.cancel_draft(session_id, draft.draft_id, draft.version)
            st.rerun()


def show_sidebar(service: ApplicationService, view: SessionView) -> None:
    with st.sidebar:
        st.markdown("**SmartDesk AI**")
        st.caption("NovaTech IT & HR help desk (fictional company)")
        if st.button("New conversation"):
            st.session_state.session_id = service.new_conversation(st.session_state.session_id)
            st.rerun()
        if view.email:
            st.markdown(f"**Your email:** {view.email}")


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
    session_id = st.session_state.session_id
    view = service.session_view(session_id)
    show_sidebar(service, view)

    history = service.history(session_id)
    for turn in history:
        with st.chat_message("user" if turn.role == "employee" else "assistant"):
            st.markdown(turn.content)
            show_citations(turn.citations)

    if view.offer_open and view.draft is None:
        show_offer_buttons(service, session_id, len(history))
    if view.draft is not None:
        show_draft_card(service, session_id, view.draft)

    if prompt := st.chat_input("Ask an IT or HR question"):
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"), st.spinner("SmartDesk is thinking..."):
            service.send_message(session_id, prompt)
        st.rerun()


main()
