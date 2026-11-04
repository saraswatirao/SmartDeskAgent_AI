"""The Ticket Status Check (ticket 09), at the Application Service seam.

Tickets are seeded in the in-memory adapter as if typed into Jira by hand, so retrieval of
Tickets created outside SmartDesk is covered (AC-D1). The scripted model only plays the Intent
Classifier: status replies are fixed wording plus Ticket data.
"""

import json
import logging

import pytest

from smartdesk.app.service import ApplicationService, Reply
from smartdesk.llm.fake import ScriptedLLM, ScriptedOutput
from smartdesk.markdown import escape
from smartdesk.observability.logging import LOGGER_NAME
from smartdesk.status.flow import (
    ASK_EMAIL,
    EXPLANATIONS,
    MORE_HINT,
    NO_MORE,
    NO_TICKETS,
    NO_UPDATES,
    NOT_FOUND,
    UNAVAILABLE,
    UPDATES_UNAVAILABLE,
    WHICH_ONE,
)
from smartdesk.ticketing.mock import InMemoryTicketing
from smartdesk.ticketing.models import EmployeeUpdate, TicketingError, TicketPage

JANE = "jane.doe@novatech.example"


def status(topic: str = "") -> dict[str, object]:
    return {
        "intent": "status_check",
        "search_query": topic,
        "ticket_topic": "none",
        "domain": "none",
        "sub_questions": [],
        "sensitive": False,
    }


class Jira(InMemoryTicketing):
    def __init__(self) -> None:
        super().__init__()
        self.search_fails = False
        self.updates_fail = False

    def find_by_email(
        self, email: str, *, page: str | None = None, page_size: int = 20
    ) -> TicketPage:
        if self.search_fails:
            raise TicketingError("unavailable")
        return super().find_by_email(email, page=page, page_size=page_size)

    def get_employee_updates(self, key: str, email: str) -> tuple[EmployeeUpdate, ...] | None:
        if self.updates_fail:
            raise TicketingError("unavailable")
        return super().get_employee_updates(key, email)


class Session:
    def __init__(self, jira: Jira, *outputs: ScriptedOutput) -> None:
        self.llm = ScriptedLLM(list(outputs))
        self.jira = jira
        self.service = ApplicationService(llm=self.llm, answers=_no_answers(), ticketing=jira)
        self.id = self.service.start_session()

    def send(self, text: str) -> Reply:
        return self.service.send_message(self.id, text)


def _no_answers():  # status checks never use the Knowledge Base
    from smartdesk.answering.engine import AnswerEngine

    class NoSearch:
        def search(self, query: str):  # type: ignore[no-untyped-def]
            raise AssertionError("status checks must not search the Knowledge Base")

        def close(self) -> None:
            pass

    return AnswerEngine(ScriptedLLM([]), NoSearch(), min_score=0.2)


def seeded(*titles: str, email: str = JANE) -> Jira:
    jira = Jira()
    for title in titles:
        jira.add_external_ticket(email, title)
    return jira


# --- the email ---------------------------------------------------------------------------------


def test_the_email_is_asked_once_and_the_reply_needs_no_model(retriever_free: None) -> None:
    session = Session(seeded("VPN drops"), status())

    assert session.send("what's the status of my ticket?").text == ASK_EMAIL
    reply = session.send(JANE)

    assert "SD-1" in reply.text and len(session.llm.calls) == 1  # the email reply is direct
    assert session.service.session_view(session.id).email == JANE


def test_an_email_in_the_question_is_used_without_asking(retriever_free: None) -> None:
    session = Session(seeded("VPN drops"), status())

    reply = session.send(f"any update on my tickets? I'm {JANE}")

    assert "SD-1" in reply.text


# --- one Ticket, a key, a topic: straight to details ------------------------------------------


def test_a_single_ticket_goes_straight_to_its_details(retriever_free: None) -> None:
    jira = seeded("VPN drops every few minutes")
    jira.set_status("SD-1", "In Progress")
    jira.add_comment("SD-1", "Internal: check the VPN gateway logs.")
    jira.add_comment("SD-1", "[Employee update] We've reset your VPN profile.")
    session = Session(jira, status())

    reply = session.send(f"did anyone look at my ticket? {JANE}")

    assert "**SD-1** · VPN drops every few minutes" in reply.text
    assert "**Status:** In Progress. " + EXPLANATIONS["in progress"] in reply.text
    assert "https://mock.invalid/browse/SD-1" in reply.text
    assert escape("We've reset your VPN profile.") in reply.text
    assert "gateway logs" not in reply.text  # unmarked comments never shown (AC-D6)


def test_a_named_key_goes_straight_to_details(retriever_free: None) -> None:
    session = Session(seeded("VPN drops", "Laptop screen cracked"), status("SD-2"))

    reply = session.send(f"what's happening with SD-2? {JANE}")

    assert reply.text.startswith("**SD-2** · Laptop screen cracked")


def test_a_topic_matching_exactly_one_title_goes_to_details(retriever_free: None) -> None:
    session = Session(seeded("VPN drops", "Laptop screen cracked"), status("VPN issue"))

    reply = session.send(f"did anyone look at my VPN issue? {JANE}")

    assert reply.text.startswith("**SD-1** · VPN drops")


def test_an_uncertain_topic_match_shows_the_list_instead_of_guessing(
    retriever_free: None,
) -> None:
    jira = seeded("VPN drops at home", "VPN slow in the office", "Payslip question")
    session = Session(jira, status("VPN issue"))

    reply = session.send(f"any news on my VPN issue? {JANE}")

    assert reply.text.startswith("Here are your tickets") and "SD-1" in reply.text
    assert "SD-2" in reply.text


# --- the list, choosing and more ---------------------------------------------------------------


def test_several_tickets_are_listed_newest_first_and_can_be_chosen(retriever_free: None) -> None:
    jira = seeded("VPN drops", "Laptop screen cracked", "Payslip question")
    session = Session(jira, status(), status(), status(), status(), status())

    listed = session.send(f"what's the status of my tickets? {JANE}")
    lines = [line for line in listed.text.splitlines() if line[:2] in {"1.", "2.", "3."}]
    assert [line.split("**")[1] for line in lines] == ["SD-3", "SD-2", "SD-1"]
    assert "To Do" in lines[0] and "updated" in lines[0]

    assert session.send("the second one").text.startswith("**SD-2**")
    session.send(f"show my tickets {JANE}")
    assert session.send("SD-1 please").text.startswith("**SD-1**")
    session.send(f"show my tickets {JANE}")


def test_a_choice_outside_the_list_asks_which_one(retriever_free: None) -> None:
    session = Session(seeded("A one", "B two"), status(), status())
    session.send(f"my tickets? {JANE}")

    assert session.send("number 9").text == WHICH_ONE


def test_long_lists_are_paged_and_more_can_be_shown(retriever_free: None) -> None:
    jira = seeded(*[f"Issue number {n}" for n in range(1, 8)])
    session = Session(jira, status(), status(), status())

    first = session.send(f"list my tickets {JANE}")
    assert MORE_HINT in first.text and "SD-7" in first.text and "SD-2" not in first.text

    more = session.send("show more")
    assert "6. **SD-2**" in more.text and "7. **SD-1**" in more.text
    assert session.send("7").text.startswith("**SD-1**")  # numbering continues across pages


def test_the_buttons_do_what_typing_does(retriever_free: None) -> None:
    jira = seeded(*[f"Issue number {n}" for n in range(1, 8)])
    session = Session(jira)  # no model calls at all: every step is a button
    session.service.view_ticket(session.id, "SD-1")  # before the email is known
    assert session.service.session_view(session.id).pending is not None

    assert session.send(JANE).text.startswith("**SD-1**")  # the button's ticket, once known
    session.service.check_my_tickets(session.id)
    view = session.service.session_view(session.id).status_view
    assert view is not None and len(view.tickets) == 5

    session.service.more_tickets(session.id)
    view = session.service.session_view(session.id).status_view
    assert view is not None and len(view.tickets) == 7 and view.next_page is None
    assert session.service.more_tickets(session.id).text == NO_MORE
    details = session.service.view_ticket(session.id, "SD-4")
    assert details.text.startswith("**SD-4**")
    assert session.service.check_my_tickets(session.id).text.startswith("Here are your tickets")


# --- nothing found, failures, privacy ---------------------------------------------------------


def test_no_tickets_is_said_clearly_without_a_ticket_offer(retriever_free: None) -> None:
    session = Session(seeded("Someone else's", email="other@novatech.example"), status())

    reply = session.send(f"what's the status of my tickets? {JANE}")

    assert reply.text == NO_TICKETS.format(email=escape(JANE))
    assert not session.service.session_view(session.id).offer_open


def test_another_employees_ticket_is_not_found(retriever_free: None) -> None:
    jira = seeded("Mine")
    jira.add_external_ticket("someone.else@novatech.example", "Theirs")  # SD-2
    session = Session(jira, status("SD-2"))

    reply = session.send(f"show me SD-2, I'm {JANE}")

    assert reply.text == NOT_FOUND.format(key="SD-2", email=escape(JANE))
    assert "Theirs" not in reply.text


def test_a_failed_lookup_is_never_reported_as_no_tickets(retriever_free: None) -> None:
    jira = seeded("VPN drops")
    jira.search_fails = True
    session = Session(jira, status())

    reply = session.send(f"my tickets? {JANE}")

    assert reply.text == UNAVAILABLE


def test_updates_that_cannot_load_still_show_the_verified_status(retriever_free: None) -> None:
    jira = seeded("VPN drops")
    jira.set_status("SD-1", "Done")
    jira.updates_fail = True
    session = Session(jira, status())

    reply = session.send(f"status? {JANE}")

    assert "**Status:** Done. " + EXPLANATIONS["done"] in reply.text
    assert UPDATES_UNAVAILABLE in reply.text


def test_a_ticket_without_updates_says_so(retriever_free: None) -> None:
    session = Session(seeded("VPN drops"), status())

    assert NO_UPDATES in session.send(f"status? {JANE}").text


def test_status_checks_log_no_ticket_content_and_survive_checkpoints(
    retriever_free: None, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    jira = seeded("VPN drops", "Laptop screen cracked")
    session = Session(jira, status(), status())
    session.send(f"my tickets {JANE}")

    session.send("the first one")

    assert not [r for r in caplog.records if "unregistered type" in r.getMessage()]
    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == LOGGER_NAME]
    assert "status_details" in {r.get("ticket_action") for r in records}
    logged = json.dumps(records)
    assert "jane.doe" not in logged and "Laptop" not in logged
    assert jira.created == []  # a status check never creates anything


@pytest.fixture
def retriever_free() -> None:
    """Marks tests that need no Knowledge Base index."""


# --- review fixes ------------------------------------------------------------------------------


def test_numbers_inside_ordinary_sentences_are_not_choices(retriever_free: None) -> None:
    session = Session(seeded("Alpha", "Beta", "Gamma"), status(), status(), status())
    session.send(f"my tickets {JANE}")

    for sentence in ["status of the ticket for my 2 laptops", "the last time I checked"]:
        reply = session.send(sentence)
        assert reply.text.startswith("Here are your tickets"), sentence  # the list, no guess


def test_clear_choices_still_work_and_the_list_survives_viewing_one(retriever_free: None) -> None:
    session = Session(seeded("Alpha", "Beta", "Gamma"), status(), status(), status(), status())
    session.send(f"my tickets {JANE}")

    assert session.send("2").text.startswith("**SD-2**")
    assert session.send("now the third one").text.startswith("**SD-1**")
    assert session.send("number 1").text.startswith("**SD-3**")
    view = session.service.session_view(session.id).status_view
    assert view is not None and len(view.tickets) == 3  # the list is kept with the details


def test_product_codes_are_not_read_as_ticket_keys(retriever_free: None) -> None:
    session = Session(seeded("HP laptop screen flickers", "VPN drops"), status("HP-15 laptop"))

    reply = session.send(f"any news on my HP-15 laptop ticket? {JANE}")

    assert reply.text.startswith("**SD-1** · HP laptop screen flickers")


def test_a_topic_match_checks_every_page_before_picking(retriever_free: None) -> None:
    titles = ["VPN drops at home", *[f"Other issue {n}" for n in range(6)]]  # SD-1 is oldest
    one = Session(seeded(*titles), status("VPN"))
    assert one.send(f"my VPN ticket? {JANE}").text.startswith("**SD-1**")

    two = Session(
        seeded("VPN slow", *[f"Other issue {n}" for n in range(5)], "VPN drops"), status("VPN")
    )
    assert two.send(f"my VPN ticket? {JANE}").text.startswith("Here are your tickets")


def test_a_described_problem_with_no_tickets_gets_an_offer(retriever_free: None) -> None:
    from smartdesk.status.flow import NO_TICKETS_OFFER

    session = Session(Jira(), status("VPN issue"))

    reply = session.send(f"did anyone look at my VPN issue? {JANE}")

    assert reply.text == NO_TICKETS_OFFER.format(email=escape(JANE))
    assert session.service.session_view(session.id).offer_open


def test_changing_the_email_clears_the_old_ticket_list(retriever_free: None) -> None:
    session = Session(
        seeded("Alpha", "Beta"),
        status(),
        {
            "intent": "email_provided",
            "search_query": "",
            "ticket_topic": "none",
            "domain": "none",
            "sub_questions": [],
            "sensitive": False,
        },
    )
    session.send(f"my tickets {JANE}")

    session.send("please use jane.doe@other.example instead")

    assert session.service.session_view(session.id).status_view is None


def test_status_cards_are_current_only_on_the_turn_that_read_them(retriever_free: None) -> None:
    session = Session(
        seeded("Alpha", "Beta"),
        status(),
        {
            "intent": "small_talk",
            "search_query": "",
            "ticket_topic": "none",
            "domain": "none",
            "sub_questions": [],
            "sensitive": False,
        },
        "Hi!",
    )
    session.send(f"my tickets {JANE}")
    view = session.service.session_view(session.id)
    assert view.status_current and view.status_view is not None
    assert view.status_view.retrieved_at is not None

    session.send("hello")

    assert not session.service.session_view(session.id).status_current


def test_a_done_ticket_is_included_in_the_list(retriever_free: None) -> None:
    jira = seeded("Alpha", "Beta")
    jira.set_status("SD-1", "Done")
    session = Session(jira, status())

    reply = session.send(f"my tickets {JANE}")

    assert "**SD-1**" in reply.text and "Done" in reply.text


def test_a_bad_email_reply_explains_and_keeps_the_question_open(retriever_free: None) -> None:
    from smartdesk.status.flow import SEVERAL_EMAILS

    session = Session(seeded("Alpha"), status())
    session.send("what's the status of my tickets?")

    assert session.send(f"{JANE} or jane@other.example").text == SEVERAL_EMAILS
    assert session.send(JANE).text.startswith("**SD-1**")  # the next direct reply still works
