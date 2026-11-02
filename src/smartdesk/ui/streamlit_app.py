"""SmartDesk chat UI (D-23).

The UI holds only UI state (the current Session ID). All conversation state is owned by the
Application Service, which is the only thing the UI calls: it renders the history and the
`session_view` (offer buttons, the Ticket Draft card, the ticket result, the Employee's email)
and always shows whether tickets go to live Jira or the mock. Buttons call service actions; a
browser refresh never repeats an action, and a repeated Confirm never creates a second Ticket
(the confirmation gate). Visual polish is ticket 35.
"""

import logging
from typing import get_args

import streamlit as st

from smartdesk.app.factory import build_service
from smartdesk.app.service import ApplicationService, SessionView
from smartdesk.config import ConfigurationError, load_settings
from smartdesk.conversation import Citation
from smartdesk.drafting.models import (
    MAX_DESCRIPTION_CHARS,
    MAX_TITLE_CHARS,
    TicketDraft,
    TicketResult,
)
from smartdesk.markdown import escape
from smartdesk.retrieval.index import IndexUnavailableError
from smartdesk.status.flow import StatusView, explanation
from smartdesk.ticketing.models import Category, Priority, TicketingError

CATEGORIES: list[Category] = list(get_args(Category))
PRIORITIES: list[Priority] = list(get_args(Priority))


def plain(text: str) -> str:
    """Show model- or Employee-written text literally, so it can't inject links or images."""
    return escape(text)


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
        creates = service.ticketing_mode != "none"
        if confirm.button(
            "Confirm and create",
            key=f"confirm-{draft.draft_id}-{draft.version}",
            type="primary",
            disabled=not creates,
            help=None if creates else "Ticket creation isn't configured.",
        ):
            with st.spinner("Creating your ticket..."):
                service.confirm_draft(session_id, draft.draft_id, draft.version)
            st.rerun()
        if cancel.button("Cancel draft", key=f"cancel-{draft.draft_id}-{draft.version}"):
            service.cancel_draft(session_id, draft.draft_id, draft.version)
            st.rerun()


def show_ticket_result(service: ApplicationService, session_id: str, result: TicketResult) -> None:
    """The latest confirmed draft: a created Ticket, or an unconfirmed one to not resubmit."""
    with st.container(border=True):
        if result.status == "created" and result.key and result.url:
            st.success(f"Ticket {result.key} created")
            where = "in Jira" if service.ticketing_mode == "jira" else "(mock ticket)"
            st.markdown(f"[Open {result.key} {where}]({result.url})")
        else:
            st.warning(
                "Ticket not confirmed. SmartDesk sent it but couldn't confirm it was created. "
                "Please don't submit it again."
            )
            if st.button("Check again", key=f"check-{result.reference}"):
                with st.spinner("Looking for your ticket..."):
                    service.check_ticket(session_id)
                st.rerun()
        st.caption(f"SmartDesk Reference: {result.reference}")


def show_status(service: ApplicationService, session_id: str, view: StatusView) -> None:
    """Ticket status cards (ticket 09): a list to choose from, or one Ticket's details."""
    if view.retrieved_at is not None:
        st.caption(f"Checked in Jira at {view.retrieved_at.astimezone():%H:%M}")
    if view.details is not None:
        details = view.details
        with st.container(border=True):
            st.markdown(f"**{details.key}** · {plain(details.title)}")
            st.markdown(f"**Status:** {plain(details.status)}  \n{explanation(details)}")
            st.caption(f"Last updated {details.updated:%d %b %Y}")
            st.markdown(f"[Open {details.key}]({details.url})")
            if view.updates is None:
                st.info("The Support Team's updates couldn't be loaded right now.")
            elif view.updates:
                st.markdown("**Updates from the Support Team**")
                for update in view.updates:
                    st.markdown(f"- {update.created:%d %b %Y}: {plain(update.text)}")
            else:
                st.caption("No updates from the Support Team yet.")
        return
    for ticket in view.tickets:
        with st.container(border=True):
            info, action = st.columns([4, 1])
            info.markdown(f"**{ticket.key}** · {plain(ticket.title)}")
            info.caption(f"{plain(ticket.status)} · updated {ticket.updated:%d %b %Y}")
            if action.button("View details", key=f"view-{ticket.key}"):
                with st.spinner(f"Loading {ticket.key}..."):
                    service.view_ticket(session_id, ticket.key)
                st.rerun()
    if view.next_page and st.button("Show more tickets", key=f"more-{len(view.tickets)}"):
        with st.spinner("Loading more tickets..."):
            service.more_tickets(session_id)
        st.rerun()


def show_ticketing_mode(service: ApplicationService) -> None:
    """Always show which ticketing is in use (Owner: never silently mock)."""
    match service.ticketing_mode:
        case "jira":
            st.success("Live Jira: confirmed drafts create real tickets.")
        case "mock":
            st.warning("Mock mode: tickets are kept in memory only. No real tickets are created.")
        case "none":
            st.info("Ticket creation isn't configured.")


def show_sidebar(service: ApplicationService, view: SessionView) -> None:
    with st.sidebar:
        st.markdown("**SmartDesk AI**")
        st.caption("NovaTech IT & HR help desk (fictional company)")
        show_ticketing_mode(service)
        if st.button("New conversation"):
            st.session_state.session_id = service.new_conversation(st.session_state.session_id)
            st.rerun()
        if service.ticketing_mode != "none" and st.button("Check my tickets"):
            with st.spinner("Looking up your tickets..."):
                service.check_my_tickets(st.session_state.session_id)
            st.rerun()
        if view.email:
            st.markdown(f"**Your email:** {plain(view.email)}")


def main() -> None:
    st.set_page_config(page_title="SmartDesk AI", page_icon=":speech_balloon:")
    st.title("SmartDesk AI")
    st.caption("NovaTech IT & HR help desk (fictional company)")

    try:
        service = get_service()
    except (ConfigurationError, IndexUnavailableError, TicketingError) as exc:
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
    elif view.ticket_result is not None:
        show_ticket_result(service, session_id, view.ticket_result)
    current = view.status_current and view.status_view is not None
    if current and view.status_view is not None and view.status_view.email == view.email:
        show_status(service, session_id, view.status_view)

    if prompt := st.chat_input("Ask an IT or HR question"):
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"), st.spinner("SmartDesk is thinking..."):
            service.send_message(session_id, prompt)
        st.rerun()


main()
