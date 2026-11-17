"""SmartDesk web UI (D-23, ticket 35): the approved NovaTech help-desk design in Streamlit.

The UI holds only UI state (the Session ID and one queued action). Everything else comes from
the Application Service, the only thing it calls: the conversation (`history`), the workspace
(`session_view`: draft, ticket result, ticket list) and the ticketing mode, which is always
shown in the header (never silently mock).

Every action, typed or clicked, is queued and then run once with live progress steps reported
by the service (`reporting_progress`). The queued action is removed before it runs, so a
browser refresh or a double click never repeats it; the confirmation gate behind Confirm also
refuses duplicates. Failures show a polite banner, never a traceback (AC-J4).

Layout (design/): a sidebar and a header bar; the welcome is one centred column; once the chat
starts, the chat (messages over the composer) and a workspace panel for drafts and tickets fill
the window side by side and scroll on their own, stacking on narrow windows. Look:
`ui/smartdesk.css` and `.streamlit/config.toml`; markup: `ui.components`.
"""

import logging
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, get_args
from zoneinfo import ZoneInfo

import streamlit as st

from smartdesk.app.factory import build_service
from smartdesk.app.service import ApplicationService, SessionView
from smartdesk.auth import AccountStore
from smartdesk.config import ConfigurationError, load_settings
from smartdesk.conversation import Turn
from smartdesk.drafting.flow import DRAFT_OUTRO
from smartdesk.drafting.models import MAX_DESCRIPTION_CHARS, MAX_TITLE_CHARS, TicketDraft
from smartdesk.kb.documents import KBValidationError
from smartdesk.markdown import escape
from smartdesk.observability.logging import log_event
from smartdesk.retrieval.index import IndexUnavailableError
from smartdesk.routing.responders import ESCALATION_OFFER_TEXT
from smartdesk.status.flow import LIST_INTRO, NO_TICKETS, UNAVAILABLE, StatusView, explanation
from smartdesk.ticketing.models import Priority, TicketingError
from smartdesk.ui import components as ui
from smartdesk.ui.discover import discover_page
from smartdesk.ui.login import authenticated_request, clear_ui, sign_in
from smartdesk.ui.source_viewer import read_source
from smartdesk.ui.theme import CSS

SERVICE_KEY = "smartdesk_service"  # UI tests place a service here instead of building one
PENDING_KEY = "sd_pending"
ERROR_KEY = "sd_error"
EDIT_KEY = "sd_editing"  # (draft ID, version) whose Edit dialog is open
ERROR_TEXT = (
    "SmartDesk couldn't finish that just now. Your conversation and any draft are kept; please "
    "try again in a moment."
)
OFFER_FALLBACK = "Would you like me to create a support ticket about this?"
LIST_START = LIST_INTRO.split("{email}")[0]  # "Here are your tickets for "
NO_TICKETS_START = NO_TICKETS.split("{email}")[0]
STATUS_ACTIONS = {"tickets", "more", "view"}
THREAD_HEIGHT = 480  # a fixed height makes Streamlit keep the newest message in view; CSS
# then sizes the list to the window (min/max-height win over height)
WORKSPACE_SPLIT = [23, 12]  # chat : workspace, about 768 : 400 px at 1440 px (design)
PRIORITIES: list[Priority] = list(get_args(Priority))

Operation = Callable[..., object]
OPERATIONS: dict[str, Operation] = {
    "send": lambda s, sid, text: s.send_message(sid, text),
    "accept": lambda s, sid: s.accept_offer(sid),
    "decline": lambda s, sid: s.decline_offer(sid),
    "edit": lambda s, sid, draft_id, version, **fields: s.edit_draft(
        sid, draft_id, version, **fields
    ),
    "confirm": lambda s, sid, draft_id, version: s.confirm_draft(sid, draft_id, version),
    "cancel": lambda s, sid, draft_id, version: s.cancel_draft(sid, draft_id, version),
    "check": lambda s, sid: s.check_ticket(sid),
    "tickets": lambda s, sid: s.check_my_tickets(sid),
    "view": lambda s, sid, key: s.view_ticket(sid, key),
    "more": lambda s, sid: s.more_tickets(sid),
}


@st.cache_resource
def get_service() -> ApplicationService:
    settings = load_settings()
    logging.basicConfig(level=settings.log_level, format="%(message)s")
    return build_service(settings)


def current_service() -> ApplicationService:
    injected = st.session_state.get(SERVICE_KEY)
    return injected if isinstance(injected, ApplicationService) else get_service()


# --- actions -----------------------------------------------------------------------------------


def queue(name: str, **kwargs: Any) -> None:
    """Queue one action and rerun; it runs once, with progress, in the chat column."""
    st.session_state.pop("sd-source", None)
    st.session_state[PENDING_KEY] = (name, kwargs)
    st.rerun()


def run_pending(service: ApplicationService, session_id: str) -> None:
    pending = st.session_state.pop(PENDING_KEY, None)  # removed first: never runs twice
    if pending is None:
        return
    name, kwargs = pending
    if name == "send":
        employee_message(kwargs["text"], "pending")
    slot = st.empty()
    show_chat_progress = name not in {"tickets", "view", "more"}
    stages: list[str] = []

    def progress(stage: str) -> None:  # called by the service as each step really starts
        if not show_chat_progress:
            return
        if not stages or stages[-1] != stage:
            stages.append(stage)
            slot.html(ui.progress_steps(stages))

    if show_chat_progress:
        slot.html(ui.progress_steps(stages))
    history_start = len(service.history(session_id))
    try:
        with service.reporting_progress(progress):
            OPERATIONS[name](service, session_id, **kwargs)
        # Sidebar/card navigation belongs in the workspace, not the visible chat.
        # Keep an email request visible when identity is still unknown.
        if name in {"tickets", "view", "more"} and service.session_view(session_id).email:
            hidden = st.session_state.setdefault("sd-hidden-navigation-turns", {})
            hidden.setdefault(session_id, set()).update(
                range(history_start, len(service.history(session_id)))
            )
    except Exception as exc:  # never show a traceback to the Employee (AC-J4)
        log_event("ui_action_failed", component="ui", error_type=type(exc).__name__)
        st.session_state[ERROR_KEY] = ERROR_TEXT
    slot.empty()
    st.rerun()


# --- the conversation --------------------------------------------------------------------------


def employee_message(text: str, key: object) -> None:
    with st.container(key=f"sd-msg-employee-{key}"):
        st.markdown(escape(text))


def assistant_message(
    turn: Turn, key: int, *, offer: bool, in_workspace: bool, service: ApplicationService
) -> None:
    """One reply bubble: the text, its Sources and, on the last reply, the open offer.

    A reply that displays a draft, a ticket list or a ticket's details shows only its lead:
    the current one is in the workspace (design), and an earlier one stays readable in a
    collapsed disclosure. SmartDesk's own replies; Ticket and Employee text in them is escaped.
    """
    text = turn.content
    if offer and text.endswith(ESCALATION_OFFER_TEXT):
        text = text[: -len(ESCALATION_OFFER_TEXT)].rstrip()  # the offer box asks instead
    with st.container(key=f"sd-msg-assistant-{key}"):
        compact = compact_reply(text)
        if compact is None:
            st.markdown(text)
        else:
            lead, pointer, full, label = compact
            if in_workspace:
                st.markdown(f"{lead} {pointer}")
            else:
                st.markdown(lead)
                with st.expander(label):
                    st.markdown(full)
        if turn.citations:
            # Multiple retrieved chunks can cite one document; show that document once.
            sources_by_id = {}
            for cited_source in turn.citations:
                sources_by_id.setdefault(cited_source.document_id, cited_source)
            sources = list(sources_by_id.values())
            with st.expander(f"Sources ({len(sources)})", expanded=True):
                for number, citation in enumerate(sources):
                    if st.button(
                        citation.title,
                        key=f"sd-source-{key}-{number}",
                        icon=":material/description:",
                        width="stretch",
                    ):
                        st.session_state["sd-source"] = (st.session_state.session_id, citation)
                        st.rerun()
        if offer:
            offer_box(turn)
        answer_feedback(service, st.session_state.session_id, key)


def answer_feedback(service: ApplicationService, session_id: str, turn: int) -> None:
    try:
        rating = service.answer_rating(session_id, turn)
        with st.container(key=f"sd-rating-{turn}", horizontal=True, gap="small"):
            for value, icon_name, label in (
                (1, "thumb_up", "Like this answer"),
                (-1, "thumb_down", "Dislike this answer"),
            ):
                if st.button(
                    "",
                    icon=f":material/{icon_name}:",
                    help=label,
                    key=f"sd-rate-{turn}-{value}",
                    width="content",
                    type="primary" if rating == value else "secondary",
                ):
                    service.rate_answer(session_id, turn, value)
                    st.rerun()
            if rating is not None:
                st.html('<span class="sd-feedback-saved">Saved</span>')
    except (OSError, sqlite3.Error):
        st.caption("Feedback isn't available right now. Please try again later.")


def close_feedback() -> None:
    st.session_state.pop("sd-feedback-open", None)


@st.dialog("Conversation feedback", width="small", on_dismiss=close_feedback)
def feedback_dialog(service: ApplicationService, session_id: str) -> None:
    # A dialog reruns as a fragment, outside main()'s request-local identity context.
    # Resolve the server-side login token again on every dialog render/submission.
    if service.requires_auth:
        store = AccountStore(load_settings(check_provider=False).auth_db_path)
        token = st.session_state.get("sd-auth-token", "")
        try:
            with authenticated_request(service, store, token):
                feedback_form(service, session_id)
        except PermissionError as exc:
            st.error(str(exc))
    else:
        feedback_form(service, session_id)


def feedback_form(service: ApplicationService, session_id: str) -> None:
    content = st.empty()
    try:
        previous = service.conversation_feedback(session_id)
        with content.container(), st.form("sd-feedback-form", border=False):
            st.write("Share feedback about your overall experience (optional).")
            comment = st.text_area(
                "Comment",
                value=previous,
                max_chars=2000,
                height=120,
                placeholder="Tell us what worked well or could be improved",
            )
            with st.container(horizontal=True, horizontal_alignment="right", gap="small"):
                cancel = st.form_submit_button("Cancel", key="sd-feedback-cancel")
                submit = st.form_submit_button(
                    "Submit feedback", type="primary", key="sd-feedback-submit"
                )
        if cancel:
            close_feedback()
            st.rerun()
        if submit:
            service.save_conversation_feedback(session_id, comment)
            content.success("Thanks—your feedback has been saved.")
            time.sleep(2)
            close_feedback()
            st.rerun()
    except ValueError as exc:
        st.info(str(exc))
    except PermissionError:
        st.error("This conversation is not available to the signed-in account.")
    except (OSError, sqlite3.Error):
        st.error("Your feedback couldn't be saved. Please try again.")


def compact_reply(text: str) -> tuple[str, str, str, str] | None:
    """(lead, pointer to the workspace, full text, disclosure label) for a reply whose content
    the workspace shows; None for any other reply."""
    draft = ui.split_draft_reply(text, DRAFT_OUTRO)
    if draft is not None:
        return draft[0], ui.DRAFT_POINTER, draft[1], "Draft shown at the time"
    status = ui.split_status_reply(text, LIST_START)
    if status is not None:
        kind, lead, full = status
        pointer = ui.TICKETS_POINTER if kind == "list" else ui.DETAILS_POINTER
        label = "Tickets shown at the time" if kind == "list" else "Details shown at the time"
        return lead, pointer, full, label
    return None


def shown_in_workspace(history: list[Turn], view: SessionView) -> set[int]:
    """The replies whose content the workspace shows right now: the latest draft reply while
    that draft is open, and the latest ticket list and details replies while they're current."""
    latest: dict[str, int] = {}
    for index, turn in enumerate(history):
        if turn.role != "assistant":
            continue
        if ui.split_draft_reply(turn.content, DRAFT_OUTRO):
            latest["draft"] = index
        elif status := ui.split_status_reply(turn.content, LIST_START):
            latest[status[0]] = index
    shown = set()
    if view.draft is not None and "draft" in latest:
        shown.add(latest["draft"])
    status = view.status_view
    if status is not None and status.email == view.email and view.status_current:
        if "list" in latest and status.tickets:
            shown.add(latest["list"])
        if "details" in latest and status.details is not None:
            shown.add(latest["details"])
    return shown


def offer_box(last: Turn) -> None:
    sentence = ESCALATION_OFFER_TEXT if last.content.endswith(ESCALATION_OFFER_TEXT) else None
    with st.container(key="sd-offer"):
        st.html(ui.offer_text(sentence or OFFER_FALLBACK))
        with st.container(horizontal=True, gap="small"):
            if st.button(
                "Yes, create a ticket", key="sd-offer-yes", type="primary", width="content"
            ):
                queue("accept")
            if st.button("No, thanks", key="sd-offer-no", width="content"):
                queue("decline")


def welcome() -> None:
    """The welcome screen: one centred column, no workspace yet (design screen 1)."""
    st.html(ui.welcome_hero())
    with st.container(key="sd-cats"):
        category_grid()
    with st.container(
        key="sd-strip",
        horizontal=True,
        horizontal_alignment="distribute",
        vertical_alignment="center",
    ):
        st.html(ui.tickets_strip(), width="content")
        if st.button("Check my tickets", key="sd-strip-tickets", width="content"):
            queue("tickets")


def category_grid() -> None:
    for start in range(0, len(ui.CATEGORIES), 2):
        columns = st.columns(2, gap="small")
        for offset, column in enumerate(columns):
            index = start + offset
            if index >= len(ui.CATEGORIES):
                break
            category = ui.CATEGORIES[index]
            with column, st.container(key=f"sd-cat-{index}"):
                st.html(ui.category_heading(category))
                for number, question in enumerate(category.questions):
                    if st.button(question, key=f"sd-q-{index}-{number}", width="stretch"):
                        queue("send", text=question)


def conversation(service: ApplicationService, session_id: str, view: SessionView) -> None:
    error = st.session_state.pop(ERROR_KEY, None)
    if error:
        st.error(error, icon=":material/error:")
    history = service.history(session_id)
    show_offer = view.offer_open and view.draft is None and PENDING_KEY not in st.session_state
    in_workspace = shown_in_workspace(history, view)
    hidden = st.session_state.get("sd-hidden-navigation-turns", {}).get(
        session_id, set()
    ) | service.hidden_navigation_turns(session_id)
    for index, turn in enumerate(history):
        if index in hidden:
            continue
        if turn.role == "employee":
            employee_message(turn.content, index)
        else:
            last = index == len(history) - 1
            assistant_message(
                turn,
                index,
                offer=last and show_offer,
                in_workspace=index in in_workspace,
                service=service,
            )
    run_pending(service, session_id)


# --- the workspace -----------------------------------------------------------------------------


def source_document(service: ApplicationService) -> bool:
    selected = st.session_state.get("sd-source")
    if selected is None or selected[0] != st.session_state.session_id:
        return False
    citation = selected[1]
    if st.button("Back to workspace", key="sd-source-back", icon=":material/arrow_back:"):
        st.session_state.pop("sd-source", None)
        st.rerun()
    # Only citations actually present in this session can open a document.
    if not any(citation in turn.citations for turn in service.history(st.session_state.session_id)):
        st.info("This source is no longer available.")
        return True
    try:
        document = read_source(load_settings(check_provider=False).kb_dir, citation)
    except (OSError, ValueError, KBValidationError, ConfigurationError):
        st.info("This source couldn't be opened. Your conversation and workspace are kept.")
        return True
    with st.container(key="sd-source-document", height=THREAD_HEIGHT, border=True):
        st.subheader(document.metadata.title)
        # Put the cited section first, retaining its full text and surrounding document.
        heading = citation.section.split(" > ")[0]
        sections = [
            section
            for section in document.sections
            if section.body.strip() or any(answer.strip() for _, answer in section.faq_entries)
        ]
        cited = [section for section in sections if section.heading == heading]
        remaining = [section for section in sections if section not in cited]
        for section in cited:
            st.html(f'<h3 class="sd-source-highlight">{ui.escape(section.heading)}</h3>')
            st.markdown(section.body)
            for question, answer in section.faq_entries:
                if answer.strip():
                    st.markdown(f"#### {escape(question)}")
                    st.markdown(answer)
        if document.purpose:
            st.markdown(document.purpose)
        for section in remaining:
            st.markdown(f"### {escape(section.heading)}")
            st.markdown(section.body)
            for question, answer in section.faq_entries:
                if answer.strip():
                    st.markdown(f"#### {escape(question)}")
                    st.markdown(answer)
    return True


def close_editor() -> None:
    st.session_state.pop(EDIT_KEY, None)


@st.dialog("Edit ticket draft", width="small", on_dismiss=close_editor)
def edit_dialog(draft: TicketDraft) -> None:
    """Edits exactly this draft version. Opened from UI state, so it survives reruns."""
    with st.container(key="sd-dialog"):
        st.html(ui.edit_subtitle(draft.version + 1))
        with st.form("sd-dlg-form", border=False):
            email = st.text_input(
                "Email", value=draft.email, disabled=current_service().requires_auth
            )
            title = st.text_input("Title", value=draft.title, max_chars=MAX_TITLE_CHARS)
            description = st.text_area(
                "Description", value=draft.description, height=120, max_chars=MAX_DESCRIPTION_CHARS
            )
            left, right = st.columns(2, gap="small")
            left.markdown(f"**Category**\n\n{draft.category}")
            priority = right.selectbox(
                "Priority", PRIORITIES, index=PRIORITIES.index(draft.priority)
            )
            with st.container(
                key="sd-dlg-actions", horizontal=True, horizontal_alignment="right", gap="small"
            ):
                cancelled = st.form_submit_button("Cancel", key="sd-dlg-cancel", width="content")
                saved = st.form_submit_button(
                    "Save changes", key="sd-dlg-save", type="primary", width="content"
                )
    if saved:
        close_editor()
        queue(
            "edit",
            draft_id=draft.draft_id,
            version=draft.version,
            email=email,
            title=title,
            description=description,
            priority=priority,
        )
    if cancelled:
        close_editor()
        st.rerun()


def draft_card(service: ApplicationService, draft: TicketDraft) -> None:
    ident = f"{draft.draft_id}-{draft.version}"  # buttons belong to exactly this version
    with st.container(key="sd-draft-card", gap=None):
        st.html(ui.draft_card(draft))
        with st.container(key="sd-draft-actions", horizontal=True, gap="small"):
            creates = service.ticketing_mode != "none"
            if st.button(
                "Confirm and create",
                key=f"sd-confirm-{ident}",
                type="primary",
                disabled=not creates,
                help=None if creates else "Ticket creation isn't configured.",
                width="stretch",
            ):
                queue("confirm", draft_id=draft.draft_id, version=draft.version)
            if st.button("Edit", key=f"sd-edit-{ident}", width="content"):
                st.session_state[EDIT_KEY] = (draft.draft_id, draft.version)
            if st.button("Cancel", key=f"sd-cancel-{ident}", width="content"):
                close_editor()
                queue("cancel", draft_id=draft.draft_id, version=draft.version)
    editing = st.session_state.get(EDIT_KEY)
    if editing == (draft.draft_id, draft.version):
        edit_dialog(draft)
    elif editing is not None:
        close_editor()  # the draft changed meanwhile: never edit an old version


def result_card(service: ApplicationService, view: SessionView) -> None:
    result = view.ticket_result
    if result is None:
        return
    if result.status == "created" and result.key and result.url:
        with st.container(key="sd-result-created"):
            st.html(ui.result_card(result))
            st.link_button(f"Open {result.key}{where_label(service)}", result.url)
        return
    with st.container(key="sd-result-uncertain"):
        st.html(ui.result_card(result))
        if st.button("Check again", key=f"sd-check-{result.reference}"):
            queue("check")


def where_label(service: ApplicationService) -> str:
    return " in Jira" if service.ticketing_mode == "jira" else " (mock ticket)"


def tickets(service: ApplicationService, view: StatusView, loading: bool) -> None:
    """Show the ticket list or the selected ticket's details."""
    st.html(ui.checked_at(view.retrieved_at, in_jira=service.ticketing_mode == "jira"))
    details = view.details
    if details is not None:
        if st.button("Back to my tickets", key="sd-back-tickets", width="content"):
            queue("tickets")
        if loading:
            st.html(ui.notice("Checking your tickets", "Getting their latest status.", "loading"))
        with st.container(key="sd-details"):
            label = f"Open {details.key}{where_label(service)}"
            st.html(
                ui.ticket_details(
                    details, explanation(details), view.updates, label, email=view.email
                )
            )
        return
    selected = details.key if details is not None else None
    with st.container(key="sd-ticket-list", gap="small"):
        for ticket in view.tickets:
            state = "on" if ticket.key == selected else "row"
            with st.container(
                key=f"sd-ticket-{state}-{ticket.key}", horizontal=True, vertical_alignment="center"
            ):
                st.html(ui.ticket_row(ticket))
                if st.button("View", key=f"sd-view-{ticket.key}", width="content"):
                    queue("view", key=ticket.key)
        if view.next_page and st.button(
            "Show more tickets", key=f"sd-more-{len(view.tickets)}", width="stretch"
        ):
            queue("more")
    if loading:
        st.html(ui.notice("Checking your tickets", "Getting their latest status.", "loading"))


def workspace(service: ApplicationService, view: SessionView, history: list[Turn]) -> None:
    """Drafts, the ticket result and the Employee's tickets, with loading, empty and error
    states for the ticket lookup. Rendered before the chat runs a queued action, so it stays
    on screen (with a loading notice) while that action runs."""
    selected_source = st.session_state.get("sd-source")
    if selected_source is not None and selected_source[0] == st.session_state.session_id:
        with st.container(key="sd-workspace"):
            source_document(service)
        return
    pending = st.session_state.get(PENDING_KEY)
    loading = pending is not None and pending[0] in STATUS_ACTIONS
    last = history[-1].content if history and history[-1].role == "assistant" else ""
    status = view.status_view
    listing = status is not None and status.email == view.email and view.status_current
    with st.container(key="sd-workspace"):
        if not listing:  # the ticket list has its own "Your tickets" heading (design)
            st.html(ui.workspace_heading())
        shown = False
        if view.draft is not None:
            draft_card(service, view.draft)
            shown = True
        elif view.ticket_result is not None and status is None:
            result_card(service, view)
            shown = True
        if status is not None and status.email == view.email:
            if view.status_current:
                tickets(service, status, loading)
            else:  # never show a status read earlier as if it were current (AC-D7)
                with st.container(key="sd-stale"):
                    st.html(ui.stale_tickets(status.retrieved_at))
                    if st.button("Refresh my tickets", key="sd-refresh", width="stretch"):
                        queue("tickets")
            shown = True
        elif loading:
            st.html(ui.notice("Checking your tickets", "Looking them up.", "loading"))
            shown = True
        elif last == UNAVAILABLE:
            st.html(
                ui.notice(
                    "Couldn't reach the ticketing system",
                    "Your tickets couldn't be checked just now. Please try again in a few minutes.",
                    "error",
                )
            )
            shown = True
        elif last.startswith(NO_TICKETS_START):
            st.html(
                ui.notice(
                    "No tickets found",
                    "There are no tickets for this email yet. Describe an issue and I can "
                    "draft one for you.",
                )
            )
            shown = True
        if not shown:
            st.html(ui.empty_workspace())


# --- page --------------------------------------------------------------------------------------


def sidebar(
    service: ApplicationService, session_id: str, view: SessionView, *, welcome: bool
) -> None:
    """Brand, actions and navigation on top; the privacy note at the bottom. The welcome
    screen lists what SmartDesk helps with, the others show the Session email (design)."""
    with st.sidebar, st.container(key="sd-side"):
        with st.container(key="sd-side-top"):
            st.html(ui.brand())
            if st.button("New conversation", key="sd-new", type="primary", width="stretch"):
                st.session_state["sd-page"] = "chat"
                st.session_state.pop(PENDING_KEY, None)
                st.session_state.pop("sd-source", None)
                close_feedback()
                st.session_state.session_id = service.new_conversation(session_id)
                st.rerun()
            with st.container(key="sd-nav"):
                discovering = st.session_state.get("sd-page") == "discover"
                browsing_history = st.session_state.get("sd-page") == "history"
                if discovering or browsing_history:
                    if st.button(
                        "Chat", key="sd-nav-chat", width="stretch", icon=":material/chat:"
                    ):
                        st.session_state["sd-page"] = "chat"
                        st.rerun()
                else:
                    st.html(ui.nav_current("Chat"))
                if service.ticketing_mode != "none" and st.button(
                    "My tickets",
                    key="sd-nav-tickets",
                    width="stretch",
                    icon=":material/confirmation_number:",
                ):
                    st.session_state["sd-page"] = "chat"
                    queue("tickets")
                if discovering:
                    st.html(ui.nav_current("Discover SmartDesk", icon_name="compass"))
                elif st.button(
                    "Discover SmartDesk",
                    key="sd-nav-discover",
                    width="stretch",
                    icon=":material/explore:",
                ):
                    st.session_state["sd-page"] = "discover"
                    st.rerun()
                if service.requires_auth and st.button(
                    "Previous conversations",
                    key="sd-nav-history",
                    width="stretch",
                    icon=":material/history:",
                ):
                    st.session_state["sd-page"] = "history"
                    st.rerun()
            if service.requires_auth or not welcome:
                st.html(ui.email_block(view.email))
            if welcome:
                st.html(ui.help_areas())
        with st.container(key="sd-side-foot"):
            if st.button(
                "Leave feedback",
                key="sd-leave-feedback",
                icon=":material/chat_bubble_outline:",
                disabled=not service.history(session_id),
            ):
                close_editor()
                st.session_state["sd-feedback-open"] = session_id
                st.rerun()
            if service.requires_auth and st.button(
                "Sign out", key="sd-sign-out", icon=":material/logout:"
            ):
                store = AccountStore(load_settings(check_provider=False).auth_db_path)
                store.logout(st.session_state["sd-auth-token"])
                service.end_session(session_id)
                clear_ui()
                st.rerun()


def is_welcome(service: ApplicationService, session_id: str, view: SessionView) -> bool:
    """Nothing has happened yet: no messages, no queued action, nothing in the workspace."""
    if PENDING_KEY in st.session_state or service.history(session_id):
        return False
    return view.draft is None and view.ticket_result is None and view.status_view is None


def render_app() -> None:
    st.set_page_config(
        page_title="SmartDesk · NovaTech help desk",
        page_icon=":material/support_agent:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.html(f"<style>{CSS}</style>")
    try:
        service = current_service()
    except (ConfigurationError, IndexUnavailableError, TicketingError) as exc:
        st.error(str(exc))
        st.stop()

    if "session_id" not in st.session_state:
        st.session_state.session_id = service.start_session()
    session_id = st.session_state.session_id
    try:
        view = service.session_view(session_id)
    except PermissionError:
        st.session_state.session_id = service.start_session()
        st.rerun()

    welcome_screen = is_welcome(service, session_id, view)
    sidebar(service, session_id, view, welcome=welcome_screen)
    if st.session_state.get("sd-feedback-open") == session_id:
        feedback_dialog(service, session_id)
    st.html(ui.header(service.ticketing_mode, compact=not welcome_screen))
    if st.session_state.get("sd-page") == "history":
        with st.container(key="sd-history"):
            st.title("Previous conversations")
            st.write("Open a saved conversation to continue where you left off.")
            try:
                saved = service.saved_conversations()
                if not saved:
                    st.info("No saved conversations yet. Start a chat to see it here.")
                for saved_id, title, updated in saved:
                    with st.container(border=True, horizontal=True, vertical_alignment="center"):
                        with st.container():
                            st.write(title)
                            timestamp = datetime.fromisoformat(updated)
                            if timestamp.tzinfo is None:
                                timestamp = timestamp.replace(tzinfo=UTC)
                            local_time = timestamp.astimezone(ZoneInfo("America/Los_Angeles"))
                            st.caption(f"Last updated: {local_time:%d %b %Y, %I:%M %p %Z}")
                        if st.button("Resume", key=f"sd-resume-{saved_id}"):
                            service.resume_conversation(saved_id)
                            st.session_state.session_id = saved_id
                            st.session_state["sd-page"] = "chat"
                            st.session_state.pop(PENDING_KEY, None)
                            st.session_state.pop("sd-source", None)
                            close_editor()
                            close_feedback()
                            st.rerun()
            except (OSError, sqlite3.Error, PermissionError):
                st.error("Saved conversations couldn't be opened. Please try again.")
            st.caption(
                "New conversation starts a fresh chat. Signing out keeps saved conversations."
            )
        return
    if st.session_state.get("sd-page") == "discover":
        with st.container(key="sd-discover"):
            discover_page(load_settings(check_provider=False).kb_dir, service, session_id)
        return
    if welcome_screen:
        with st.container(key="sd-welcome-page"), st.container(key="sd-welcome"):
            error = st.session_state.pop(ERROR_KEY, None)
            if error:
                st.error(error, icon=":material/error:")
            welcome()
        prompt = composer()  # pinned under the welcome column
    else:
        with st.container(key="sd-split"):
            chat, work = st.columns(WORKSPACE_SPLIT, gap=None)
            with work:  # first, so it stays on screen while the chat runs a queued action
                workspace(service, view, service.history(session_id))
            with chat, st.container(key="sd-chat"):
                with st.container(
                    key="sd-thread", height=THREAD_HEIGHT, border=False, autoscroll=True
                ):
                    conversation(service, session_id, view)
                prompt = composer()  # at the foot of the chat column (design)
    if prompt:
        queue("send", text=prompt)


def composer() -> str | None:
    return st.chat_input("Ask an IT or HR question", key="sd-composer")


def main() -> None:
    # Injected offline services are used by the UI test suite. Production services require auth.
    injected = st.session_state.get(SERVICE_KEY)
    if isinstance(injected, ApplicationService) and not injected.requires_auth:
        render_app()
        return
    st.set_page_config(
        page_title="SmartDesk · NovaTech help desk",
        page_icon=":material/support_agent:",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.html(f"<style>{CSS}</style>")
    try:
        settings = load_settings(check_provider=False)
        identity = sign_in(AccountStore(settings.auth_db_path))
        if identity is None:
            return
        service = current_service()
        with service.authenticated(identity):
            render_app()
    except (ConfigurationError, IndexUnavailableError, TicketingError) as exc:
        st.error(str(exc))


main()
