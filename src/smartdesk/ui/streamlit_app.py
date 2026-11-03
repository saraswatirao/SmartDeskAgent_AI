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
from collections.abc import Callable
from typing import Any, get_args

import streamlit as st

from smartdesk.app.factory import build_service
from smartdesk.app.service import ApplicationService, SessionView
from smartdesk.config import ConfigurationError, load_settings
from smartdesk.conversation import Turn
from smartdesk.drafting.flow import DRAFT_OUTRO
from smartdesk.drafting.models import MAX_DESCRIPTION_CHARS, MAX_TITLE_CHARS, TicketDraft
from smartdesk.markdown import escape
from smartdesk.observability.logging import log_event
from smartdesk.retrieval.index import IndexUnavailableError
from smartdesk.routing.responders import ESCALATION_OFFER_TEXT
from smartdesk.status.flow import LIST_INTRO, NO_TICKETS, UNAVAILABLE, StatusView, explanation
from smartdesk.ticketing.models import Category, Priority, TicketingError
from smartdesk.ui import components as ui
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
CATEGORIES: list[Category] = list(get_args(Category))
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
    stages: list[str] = []

    def progress(stage: str) -> None:  # called by the service as each step really starts
        if not stages or stages[-1] != stage:
            stages.append(stage)
            slot.html(ui.progress_steps(stages))

    slot.html(ui.progress_steps(stages))
    try:
        with service.reporting_progress(progress):
            OPERATIONS[name](service, session_id, **kwargs)
    except Exception as exc:  # never show a traceback to the Employee (AC-J4)
        log_event("ui_action_failed", component="ui", error_type=type(exc).__name__)
        st.session_state[ERROR_KEY] = ERROR_TEXT
    slot.empty()
    st.rerun()


# --- the conversation --------------------------------------------------------------------------


def employee_message(text: str, key: object) -> None:
    with st.container(key=f"sd-msg-employee-{key}"):
        st.markdown(escape(text))


def assistant_message(turn: Turn, key: object, *, offer: bool, in_workspace: bool) -> None:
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
            st.html(ui.sources([(c.document_id, c.title, c.section) for c in turn.citations]))
        if offer:
            offer_box(turn)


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
    for index, turn in enumerate(history):
        if turn.role == "employee":
            employee_message(turn.content, index)
        else:
            last = index == len(history) - 1
            assistant_message(
                turn, index, offer=last and show_offer, in_workspace=index in in_workspace
            )
    run_pending(service, session_id)


# --- the workspace -----------------------------------------------------------------------------


def close_editor() -> None:
    st.session_state.pop(EDIT_KEY, None)


@st.dialog("Edit ticket draft", width="small", on_dismiss=close_editor)
def edit_dialog(draft: TicketDraft) -> None:
    """Edits exactly this draft version. Opened from UI state, so it survives reruns."""
    with st.container(key="sd-dialog"):
        st.html(ui.edit_subtitle(draft.version + 1))
        with st.form("sd-dlg-form", border=False):
            email = st.text_input("Email", value=draft.email)
            title = st.text_input("Title", value=draft.title, max_chars=MAX_TITLE_CHARS)
            description = st.text_area(
                "Description", value=draft.description, height=120, max_chars=MAX_DESCRIPTION_CHARS
            )
            left, right = st.columns(2, gap="small")
            category = left.selectbox(
                "Category", CATEGORIES, index=CATEGORIES.index(draft.category)
            )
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
            category=category,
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
    """The ticket list (the selected one highlighted), Show more, and the selected details."""
    st.html(ui.checked_at(view.retrieved_at, in_jira=service.ticketing_mode == "jira"))
    details = view.details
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
    if details is not None:
        with st.container(key="sd-details"):
            label = f"Open {details.key}{where_label(service)}"
            st.html(ui.ticket_details(details, explanation(details), view.updates, label))


def workspace(service: ApplicationService, view: SessionView, history: list[Turn]) -> None:
    """Drafts, the ticket result and the Employee's tickets, with loading, empty and error
    states for the ticket lookup. Rendered before the chat runs a queued action, so it stays
    on screen (with a loading notice) while that action runs."""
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
        elif view.ticket_result is not None:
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
                st.session_state.pop(PENDING_KEY, None)
                st.session_state.session_id = service.new_conversation(session_id)
                st.rerun()
            with st.container(key="sd-nav"):
                st.html(ui.nav_current("Chat"))
                if service.ticketing_mode != "none" and st.button(
                    "My tickets", key="sd-nav-tickets", width="stretch"
                ):
                    queue("tickets")
            st.html(ui.help_areas() if welcome else ui.email_block(view.email))
        with st.container(key="sd-side-foot"):
            st.html(ui.privacy_note())


def is_welcome(service: ApplicationService, session_id: str, view: SessionView) -> bool:
    """Nothing has happened yet: no messages, no queued action, nothing in the workspace."""
    if PENDING_KEY in st.session_state or service.history(session_id):
        return False
    return view.draft is None and view.ticket_result is None and view.status_view is None


def main() -> None:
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
    view = service.session_view(session_id)

    welcome_screen = is_welcome(service, session_id, view)
    sidebar(service, session_id, view, welcome=welcome_screen)
    st.html(ui.header(service.ticketing_mode, compact=not welcome_screen))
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


main()
