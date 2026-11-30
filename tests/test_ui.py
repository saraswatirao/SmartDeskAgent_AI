"""The Streamlit UI end to end (ticket 35), with Streamlit's AppTest.

The real app script runs against an injected Application Service (a scripted model, a
Knowledge Base search that finds nothing, and the in-memory ticketing adapter), so no network or
model is used. The tests click the same buttons an Employee would: starter questions, the offer,
the draft card's Edit dialog, Confirm, the ticket list, and the error and uncertain states.
"""

from collections.abc import Iterator
from html import escape
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from smartdesk.answering.engine import AnswerEngine
from smartdesk.app.service import ApplicationService
from smartdesk.conversation import Citation, Turn
from smartdesk.llm.fake import ScriptedLLM, ScriptedOutput
from smartdesk.ticketing.mock import InMemoryTicketing
from smartdesk.ticketing.models import CreatedTicket, NewTicket, TicketingError
from smartdesk.ui import components as ui

SERVICE_KEY = "smartdesk_service"
APP = str(Path(__file__).parents[1] / "src" / "smartdesk" / "ui" / "streamlit_app.py")
JANE = "jane.doe@novatech.example"
INTENTS = (
    "knowledge_base_question",
    "personal_request",
    "ticket_request",
    "email_provided",
    "draft_edit",
    "draft_cancel",
    "draft_confirm",
    "status_check",
    "out_of_scope",
    "small_talk",
)


def intent(name: str, topic: str = "none") -> dict[str, object]:
    return {
        "intent": name,
        "search_query": "",
        "ticket_topic": topic,
        "domain": "none",
        "sub_questions": [],
        "sensitive": False,
    }


PROPOSAL = {
    "title": "Free parking at the office",
    "description": "The employee wants to know whether there is free parking at the office.",
    "category": "HR",
    "category_uncertain": False,
    "needs_detail": False,
}


class NoEvidence:
    """A Knowledge Base search that finds nothing, so every question is unanswered."""

    def search(self, query: str) -> list[Any]:
        return []

    def close(self) -> None:
        pass


class Ticketing(InMemoryTicketing):
    def __init__(self) -> None:
        super().__init__()
        self.failure: Exception | None = None

    def create_ticket(self, ticket: NewTicket) -> CreatedTicket:
        if self.failure is not None:
            raise self.failure
        return super().create_ticket(ticket)


def app(*outputs: ScriptedOutput, ticketing: Ticketing | None = None) -> AppTest:
    llm = ScriptedLLM(list(outputs))
    service = ApplicationService(
        llm=llm,
        answers=AnswerEngine(llm, NoEvidence(), min_score=0.2),
        ticketing=ticketing or Ticketing(),
    )
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["smartdesk_service"] = service
    return at.run()


def html(at: AppTest) -> str:
    return "\n".join(str(getattr(block, "value", "")) for block in at.get("html"))


def text(at: AppTest) -> str:
    return "\n".join(m.value for m in at.markdown) + html(at)


def ok(at: AppTest) -> AppTest:
    assert not at.exception, [e.value for e in at.exception]
    return at


def to_draft(ticketing: Ticketing | None = None, *more: ScriptedOutput) -> AppTest:
    """Unanswered question → "Yes, create a ticket" → email → the draft card."""
    at = app(intent("knowledge_base_question"), PROPOSAL, *more, ticketing=ticketing)
    at.chat_input[0].set_value("Is there free parking at the office?").run()
    at.button(key="sd-offer-yes").click().run()
    at.chat_input[0].set_value(JANE).run()
    return ok(at)


def draft_button(at: AppTest, prefix: str) -> Any:
    return next(b for b in at.button if b.key and b.key.startswith(prefix))


@pytest.fixture(autouse=True)
def quiet_streamlit(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    yield


# --- welcome, header and sidebar -----------------------------------------------------------------


def test_the_welcome_screen_matches_the_design() -> None:
    at = ok(app())

    page = html(at)
    assert "Hi, how can I help today?" in page
    assert "Mock mode · no real tickets are created" in page  # the mode is always visible
    for category in ui.CATEGORIES:
        assert escape(category.title) in page
    starters = [b.label for b in at.button if b.key and b.key.startswith("sd-q-")]
    assert starters == [q for c in ui.CATEGORIES for q in c.questions]
    assert "I can't see personal records" not in page and "I can help with" in page
    assert "Not given yet" not in page  # the email shows once the chat starts (design)
    assert at.button(key="sd-strip-tickets").label == "Check my tickets"
    assert "No ticket draft yet" not in page  # the welcome has no workspace (design screen 1)


def test_a_starter_question_is_sent_like_a_typed_message() -> None:
    at = app(intent("knowledge_base_question"))

    at.button(key="sd-q-1-0").click().run()

    ok(at)
    assert "How do I request time off?" in at.markdown[0].value
    assert any("don't have information" in m.value for m in at.markdown)
    assert at.button(key="sd-offer-yes").label == "Yes, create a ticket"
    page = html(at)
    assert "Hi, how can I help today?" not in page  # the welcome gives way to the chat
    assert "No ticket draft yet" in page  # the workspace panel appears beside the chat
    assert ">Mock mode</span>" in page  # the short badge, full wording as its accessible name
    assert 'aria-label="Mock mode · no real tickets are created"' in page


def test_declining_the_offer_creates_nothing() -> None:
    ticketing = Ticketing()
    at = app(intent("knowledge_base_question"), ticketing=ticketing)
    at.chat_input[0].set_value("Is there free parking at the office?").run()

    at.button(key="sd-offer-no").click().run()

    ok(at)
    assert any("won't create a ticket" in m.value for m in at.markdown)
    assert ticketing.created == []


# --- the draft card, editing and confirming --------------------------------------------------


def test_the_draft_appears_in_the_workspace_and_the_email_in_the_sidebar() -> None:
    at = to_draft()

    page = html(at)
    assert "Ticket draft" in page and "Version 1" in page
    assert "Free parking at the office" in page and "Category · HR" in page
    assert "Priority · Medium" in page and "Nothing has been sent yet." in page
    assert JANE in page  # the sidebar and the card show the Session email


def test_the_edit_dialog_saves_a_new_version() -> None:
    at = to_draft()
    draft_button(at, "sd-edit-").click().run()
    ok(at)

    at.text_input[1].set_value("Free parking at the Pune office")  # 0: email, 1: title
    assert len(at.selectbox) == 1 and at.selectbox[0].label == "Priority"
    assert any("**Category**" in message.value for message in at.markdown)
    at.selectbox[0].set_value("High")
    next(b for b in at.button if b.label == "Save changes").click().run()

    ok(at)
    page = html(at)
    assert "Version 2" in page and "Free parking at the Pune office" in page
    assert "Priority · High" in page


def test_the_chat_points_to_the_workspace_instead_of_repeating_the_draft() -> None:
    at = to_draft()

    replies = [m.value for m in at.markdown]
    assert any(ui.DRAFT_POINTER in r for r in replies)
    assert not any("**Title:**" in r or "**Description:**" in r for r in replies)
    assert not at.expander  # the current draft is only on the card


def test_an_earlier_draft_version_stays_readable_in_the_chat() -> None:
    at = to_draft()
    draft_button(at, "sd-edit-").click().run()
    at.selectbox[0].set_value("High")
    next(b for b in at.button if b.label == "Save changes").click().run()

    ok(at)
    assert [e.label for e in at.expander] == ["Draft shown at the time"]  # version 1
    assert sum(ui.DRAFT_POINTER in m.value for m in at.markdown) == 1  # version 2


def test_a_stale_confirm_from_an_old_version_creates_nothing() -> None:
    ticketing = Ticketing()
    at = to_draft(ticketing)
    stale_confirm = draft_button(at, "sd-confirm-")
    service = at.session_state[SERVICE_KEY]
    draft = service.session_view(at.session_state["session_id"]).draft
    service.edit_draft(at.session_state["session_id"], draft.draft_id, 1, priority="High")

    stale_confirm.click().run()  # e.g. a second browser tab still showing version 1

    ok(at)
    assert ticketing.created == []
    assert "Version 2" in html(at) and "Priority · High" in html(at)


def test_the_edit_dialog_closes_when_the_draft_changed_meanwhile() -> None:
    at = to_draft()
    draft_button(at, "sd-edit-").click().run()
    assert any(b.label == "Save changes" for b in at.button)
    service = at.session_state[SERVICE_KEY]
    draft = service.session_view(at.session_state["session_id"]).draft
    service.edit_draft(at.session_state["session_id"], draft.draft_id, 1, title="Parking")

    at.run()

    ok(at)
    assert not any(b.label == "Save changes" for b in at.button)  # never edit an old version
    assert "Version 2" in html(at)


def test_a_draft_reply_splits_into_its_lead_and_the_draft() -> None:
    outro = "If it looks right, confirm it."
    reply = f"Here's your ticket draft.\n\n**Title:** VPN\n\n**Priority:** High\n\n{outro}"

    assert ui.split_draft_reply(reply, outro) == (
        "Here's your ticket draft.",
        "**Title:** VPN\n\n**Priority:** High",
    )
    assert ui.split_draft_reply("Your ticket SD-1 has been created.", outro) is None


def test_confirming_creates_one_ticket_and_shows_the_result_card() -> None:
    ticketing = Ticketing()
    at = to_draft(ticketing)
    confirm = draft_button(at, "sd-confirm-")

    confirm.click().run()

    ok(at)
    assert len(ticketing.created) == 1
    page = html(at)
    assert "Ticket SD-1 created" in page and "SmartDesk Reference SDR-" in page
    assert at.get("link_button")[0].proto.label == "Open SD-1 (mock ticket)"
    assert not [b for b in at.button if b.key and b.key.startswith("sd-confirm-")]


def test_replaying_a_confirm_for_the_same_version_creates_no_second_ticket() -> None:
    ticketing = Ticketing()
    at = to_draft(ticketing)
    session_id = at.session_state["session_id"]
    draft = at.session_state[SERVICE_KEY].session_view(session_id).draft
    draft_button(at, "sd-confirm-").click().run()
    assert len(ticketing.created) == 1

    # A double click or a refreshed tab replaying the queued Confirm for that same version
    # goes through the same service call and confirmation gate as the button.
    at.session_state["sd_pending"] = (
        "confirm",
        {"draft_id": draft.draft_id, "version": draft.version},
    )
    at.run()

    ok(at)
    assert len(ticketing.created) == 1
    assert "already submitted" in at.markdown[-1].value


def test_cancelling_from_the_card_creates_nothing() -> None:
    ticketing = Ticketing()
    at = to_draft(ticketing)

    draft_button(at, "sd-cancel-").click().run()

    ok(at)
    assert ticketing.created == [] and "No ticket draft yet" in html(at)


# --- error states ------------------------------------------------------------------------------


def test_a_certain_failure_keeps_the_draft_and_explains() -> None:
    ticketing = Ticketing()
    at = to_draft(ticketing)
    ticketing.failure = TicketingError("unavailable")

    draft_button(at, "sd-confirm-").click().run()

    ok(at)
    assert any("couldn't reach the ticketing system" in m.value for m in at.markdown)
    assert "Ticket draft" in html(at)  # the draft is kept for another try


def test_an_uncertain_outcome_shows_the_warning_card_with_check_again() -> None:
    ticketing = Ticketing()
    at = to_draft(ticketing)
    ticketing.failure = TicketingError("uncertain")

    draft_button(at, "sd-confirm-").click().run()

    ok(at)
    page = html(at)
    assert "Ticket not confirmed" in page and "Please don't submit it again." in page
    check = next(b for b in at.button if b.key and b.key.startswith("sd-check-"))
    check.click().run()
    assert any("still can't confirm" in m.value for m in ok(at).markdown)


def test_an_unexpected_failure_shows_a_polite_banner_not_a_traceback() -> None:
    at = app()  # no scripted model outputs: the classifier call fails

    at.chat_input[0].set_value("hello").run()

    ok(at)  # the app itself did not crash
    assert at.error and "couldn't finish that just now" in at.error[0].value
    assert "Traceback" not in text(at)


# --- ticket status ---------------------------------------------------------------------------


def test_my_tickets_lists_status_cards_and_opens_details() -> None:
    ticketing = Ticketing()
    ticketing.add_external_ticket(JANE, "VPN disconnects every few minutes")
    ticketing.add_external_ticket(JANE, "Laptop screen cracked")
    ticketing.set_status("SD-1", "In Progress")
    ticketing.add_comment("SD-1", "[Employee update] Earlier investigation update.")
    ticketing.add_comment("SD-1", "[Employee update] We've reset your VPN profile.")
    ticketing.add_comment("SD-1", "Internal: check the gateway logs.")
    at = app(intent("status_check"), ticketing=ticketing)
    at.chat_input[0].set_value("What's the status of my tickets?").run()
    at.chat_input[0].set_value(JANE).run()  # the direct reply to the email question

    ok(at)
    page = html(at)
    assert "Checked at" in page and "in Jira" not in page  # mock mode never claims Jira
    assert "sd-pill-progress" in page and "In Progress" in page and "To Do" in page

    at.button(key="sd-view-SD-1").click().run()

    page = html(ok(at))
    assert "The Support Team is working on it." in page
    assert "We&#x27;ve reset your VPN profile." in page  # escaped Support Team text
    assert "gateway logs" not in page  # unmarked comments are never shown
    assert "Earlier investigation update." not in page
    assert "Latest update from the Support Team" in page
    details_card = next(
        getattr(block, "value", "")
        for block in at.get("html")
        if 'class="sd-details-head"' in str(getattr(block, "value", ""))
    )
    assert "<span>Email</span>" in details_card and JANE in details_card
    for label in ("Category", "Priority", "Created on", "Updated on"):
        assert label in page


def test_the_sidebar_button_checks_tickets_once_the_email_is_known() -> None:
    ticketing = Ticketing()
    ticketing.add_external_ticket(JANE, "VPN disconnects every few minutes")
    at = to_draft(ticketing)

    at.button(key="sd-nav-tickets").click().run()

    assert "VPN disconnects every few minutes" in html(ok(at))
    assert "sd-view-SD-1" in [button.key for button in at.button]
    assert "sd-details" not in container_keys(at)
    assert not any("Check my tickets." in message.value for message in at.markdown)


def test_sidebar_ticket_list_waits_for_view_after_collecting_email() -> None:
    ticketing = Ticketing()
    ticketing.add_external_ticket(JANE, "VPN disconnects every few minutes")
    at = app(ticketing=ticketing)
    at.button(key="sd-nav-tickets").click().run()
    at.chat_input[0].set_value(JANE).run()
    assert "sd-view-SD-1" in [button.key for button in ok(at).button]
    assert "sd-details" not in container_keys(at)


# --- what is never shown ---------------------------------------------------------------------


def test_no_intent_labels_or_internals_are_ever_shown() -> None:
    at = to_draft()

    shown = text(at)
    for label in INTENTS:
        assert label not in shown
    assert "search_query" not in shown and "ticket_topic" not in shown


def test_ticket_text_is_shown_literally_never_as_markup() -> None:
    hostile = '<img src=x onerror="alert(1)"> [click](http://evil)'
    ticketing = Ticketing()
    ticketing.add_external_ticket(JANE, hostile)
    at = app(intent("status_check"), ticketing=ticketing)
    at.chat_input[0].set_value(f"my tickets {JANE}").run()

    page = html(ok(at))
    assert "<img src=x" not in page and "&lt;img src=x" in page


# --- presentation pieces -----------------------------------------------------------------------


def test_progress_shows_only_steps_that_have_started_the_last_in_progress() -> None:
    page = ui.progress_steps(["Understanding your message", "Writing your ticket draft"])

    assert page.count("sd-step-done") == 1 and page.count("sd-step-active") == 1
    assert page.index("Understanding your message") < page.index("Writing your ticket draft")
    assert 'role="status"' in page
    assert "Working on it" in ui.progress_steps([])  # before the first step is reported


def test_sources_are_an_open_disclosure_with_escaped_text() -> None:
    page = ui.sources([("HR-01", "Leave Policy", "Sick leave"), ("IT-02", "<b>VPN</b>", "")])

    assert page.startswith('<details class="sd-sources" open><summary>Sources (2)</summary>')
    assert f"Leave Policy {chr(0x203A)} Sick leave" in page
    assert "&lt;b&gt;VPN&lt;/b&gt;" in page and "<b>VPN</b>" not in page


def test_clicking_source_opens_document_without_changing_conversation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = app()
    service = at.session_state[SERVICE_KEY]
    cited = Citation(
        "IT-02#installing-novaconnect",
        "IT-02",
        "VPN and Remote Access",
        "Installing NovaConnect",
        "it-support/IT-02-vpn-remote-access.md",
    )
    second_section = Citation(
        "IT-02#when-you-need-the-vpn",
        "IT-02",
        "VPN and Remote Access",
        "When you need the VPN",
        "it-support/IT-02-vpn-remote-access.md",
    )
    history = [
        Turn("employee", "How do I install the VPN?"),
        Turn("assistant", "Use the portal.", (cited, second_section, cited)),
    ]
    monkeypatch.setattr(service, "history", lambda _: history)
    at.run()
    assert len([b for b in at.button if b.label == "VPN and Remote Access"]) == 1
    assert any(expander.label == "Sources (1)" for expander in at.expander)
    at.button(key="sd-source-1-0").click().run()
    ok(at)
    assert "Source document" not in html(at)
    assert "sd-workspace" in container_keys(at)
    assert not at.caption
    assert any("FAQ" in message.value for message in at.markdown)
    assert any("Windows" in message.value for message in at.markdown)
    assert "Knowledge base · read-only" not in text(at)
    assert "IT-02" not in text(at)
    assert len(service.history(at.session_state.session_id)) == 2
    at.button(key="sd-source-back").click().run()
    assert "Source document" not in html(ok(at))
    assert "No ticket draft yet" in html(at)


# --- the Status screen -------------------------------------------------------------------------


class FailingLookups(Ticketing):
    def find_by_email(self, email: str, *, page: str | None = None, page_size: int = 20) -> Any:
        raise TicketingError("unavailable")


def container_keys(at: AppTest) -> set[str]:
    """The keys of the rendered containers (their block IDs end with the key)."""
    keys: set[str] = set()

    def walk(node: Any) -> None:
        block_id = str(getattr(getattr(node, "proto", None), "id", ""))
        if "-sd-" in block_id:
            keys.add(block_id[block_id.index("-sd-") + 1 :])
        for child in getattr(node, "children", {}).values():
            walk(child)

    walk(at._tree)
    return keys


def my_tickets(ticketing: Ticketing) -> AppTest:
    at = app(intent("status_check"), ticketing=ticketing)
    at.chat_input[0].set_value("What's the status of my tickets?").run()
    at.chat_input[0].set_value(JANE).run()
    return ok(at)


def test_the_ticket_list_is_in_the_workspace_not_repeated_in_the_chat() -> None:
    ticketing = Ticketing()
    ticketing.add_external_ticket(JANE, "VPN disconnects every few minutes")
    ticketing.add_external_ticket(JANE, "Laptop screen cracked")
    at = my_tickets(ticketing)

    replies = [m.value for m in at.markdown]
    assert any(ui.TICKETS_POINTER in r for r in replies)
    assert not any("1. **SD-" in r for r in replies)  # the rows are only in the workspace
    assert "VPN disconnects every few minutes" in html(at)

    at.button(key="sd-view-SD-1").click().run()

    page = html(ok(at))
    assert not any(ui.DETAILS_POINTER in m.value for m in at.markdown)
    assert not at.expander
    assert "Open SD-1 (mock ticket)" in page  # the details' link, labelled honestly
    keys = [b.key for b in at.button]
    assert "sd-view-SD-1" not in keys and "sd-view-SD-2" not in keys
    at.button(key="sd-back-tickets").click().run()
    keys = [b.key for b in ok(at).button]
    assert "sd-view-SD-1" in keys and "sd-view-SD-2" in keys
    assert "sd-details" not in container_keys(at)


def test_the_selected_ticket_replaces_the_list() -> None:
    ticketing = Ticketing()
    ticketing.add_external_ticket(JANE, "VPN disconnects every few minutes")
    ticketing.add_external_ticket(JANE, "Laptop screen cracked")
    at = my_tickets(ticketing)

    at.button(key="sd-view-SD-2").click().run()

    keys = container_keys(ok(at))
    assert "sd-ticket-on-SD-2" not in keys and "sd-ticket-row-SD-1" not in keys
    assert "sd-details" in keys


def test_show_more_tickets_adds_the_next_page() -> None:
    ticketing = Ticketing()
    for number in range(6):  # one more than a page
        ticketing.add_external_ticket(JANE, f"Issue number {number}")
    at = my_tickets(ticketing)
    assert len([b for b in at.button if b.key and b.key.startswith("sd-view-")]) == 5

    next(b for b in at.button if b.key and b.key.startswith("sd-more-")).click().run()

    ok(at)
    assert len([b for b in at.button if b.key and b.key.startswith("sd-view-")]) == 6
    assert not [b for b in at.button if b.key and b.key.startswith("sd-more-")]


def test_no_tickets_shows_an_empty_state_in_the_workspace() -> None:
    at = my_tickets(Ticketing())

    assert "No tickets found" in html(at)


def test_an_unreachable_ticketing_system_shows_an_error_in_the_workspace() -> None:
    at = my_tickets(FailingLookups())

    page = html(at)
    assert "Couldn&#x27;t reach the ticketing system" in page and 'role="alert"' in page


def test_a_status_reply_splits_into_its_lead_and_the_text() -> None:
    listing = "Here are your tickets for a@b.example, most recently updated first:\n\n1. **SD-1**"
    details = "**SD-1** · VPN\n\n**Status:** In Progress. The Support Team is working on it."

    assert ui.split_status_reply(listing, "Here are your tickets for ") == (
        "list",
        "Here are your tickets for a@b.example, most recently updated first.",
        listing,
    )
    assert ui.split_status_reply(details, "Here are your tickets for ") == (
        "details",
        "**SD-1** · VPN.",
        details,
    )
    assert ui.split_status_reply("I couldn't find ticket SD-9.", "Here are") is None


def test_notices_mark_loading_and_errors_for_assistive_technology() -> None:
    assert 'role="status"' in ui.notice("Checking Jira", "Looking up your tickets.", "loading")
    assert 'role="alert"' in ui.notice("Couldn't reach Jira", "Try again.", "error")
    assert "&lt;b&gt;" in ui.notice("<b>", "x")
