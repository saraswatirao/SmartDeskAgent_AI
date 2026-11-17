"""Ticket Drafts from the conversation (ticket 06), at the Application Service seam.

The scripted fake model plays the Intent Classifier, the answer generator and the draft writer.
The in-memory ticketing adapter is passed to the service to prove nothing is ever created here:
creation needs the confirmation gate (ticket 07).
"""

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from smartdesk.answering.engine import AnswerEngine
from smartdesk.app.service import ApplicationService, Reply
from smartdesk.drafting.emails import emails_in, is_valid_email
from smartdesk.drafting.flow import (
    ASK_DETAIL,
    ASK_EMAIL,
    DRAFT_ALREADY,
    DRAFT_CANCELLED,
    DRAFT_INTRO,
    EDIT_UNCLEAR,
    INVALID_EMAIL,
    NO_EMAIL_FOUND,
    NO_OPEN_OFFER,
    OFFER_DECLINED,
    REQUEST_CANCELLED,
    SEVERAL_EMAILS,
    STALE_DRAFT,
)
from smartdesk.drafting.models import (
    DraftChanges,
    StaleDraftError,
    TicketDraft,
    apply_changes,
    check_current,
    clip,
    new_draft,
)
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder, ScriptedLLM, ScriptedOutput
from smartdesk.observability.logging import LOGGER_NAME
from smartdesk.retrieval.index import Retriever, build_index, expectations_for, open_index
from smartdesk.routing.responders import ESCALATION_OFFER_TEXT, UnresolvedRequest
from smartdesk.ticketing.mock import InMemoryTicketing

FIXTURES = Path(__file__).parent / "fixtures" / "kb"
MIN_SCORE = 0.2
JANE = "jane.doe@novatech.example"
GAP = "printer toner cartridge jammed"  # stopped by the retrieval gate: an Unanswered Question


def intent(name: str, search_query: str = "", topic: str = "none") -> dict[str, object]:
    return {
        "intent": name,
        "search_query": search_query,
        "ticket_topic": topic,
        "domain": "none",
        "sub_questions": [],
        "sensitive": False,
    }


def proposal(
    title: str = "Printer toner cartridge jammed",
    description: str = "The employee's printer toner cartridge is jammed.",
    category: str = "IT",
    *,
    uncertain: bool = False,
    needs_detail: bool = False,
) -> dict[str, object]:
    return {
        "title": title,
        "description": description,
        "category": category,
        "category_uncertain": uncertain,
        "needs_detail": needs_detail,
    }


def edit(
    *,
    title: str = "",
    add: str = "",
    replace: str = "",
    category: str = "unchanged",
    priority: str = "unchanged",
    understood: bool = True,
) -> dict[str, object]:
    return {
        "title": title,
        "add_to_description": add,
        "replace_description": replace,
        "category": category,
        "priority": priority,
        "understood": understood,
    }


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    opened = open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=5)
    yield opened
    opened.close()


class Session:
    def __init__(self, llm: ScriptedLLM, retriever: Retriever) -> None:
        self.llm = llm
        self.ticketing = InMemoryTicketing()
        engine = AnswerEngine(llm, retriever, min_score=MIN_SCORE)
        self.service = ApplicationService(llm=llm, answers=engine, ticketing=self.ticketing)
        self.id = self.service.start_session()

    def send(self, text: str) -> Reply:
        return self.service.send_message(self.id, text)

    def accept(self) -> Reply:
        return self.service.accept_offer(self.id)

    @property
    def draft(self) -> TicketDraft | None:
        return self.service.session_view(self.id).draft

    def current(self) -> TicketDraft:
        draft = self.draft
        assert draft is not None
        return draft


def drafted(session: Session) -> TicketDraft:
    """Reach a draft through an Unanswered Question, the offer button and the email."""
    session.send(GAP)
    session.accept()
    session.send(f"It's {JANE}")
    return session.current()


def to_draft(*more: ScriptedOutput) -> list[ScriptedOutput]:
    """Scripted outputs for `drafted`, then any more."""
    return [intent("knowledge_base_question"), proposal(), *more]


# --- starting a draft --------------------------------------------------------------------------


def test_accepting_the_offer_asks_for_the_email_then_shows_the_draft(retriever: Retriever) -> None:
    session = Session(ScriptedLLM(to_draft()), retriever)
    offered = session.send(GAP)
    assert offered.text.endswith(ESCALATION_OFFER_TEXT)
    assert session.service.session_view(session.id).offer_open

    asked = session.accept()
    assert asked.text == ASK_EMAIL
    assert session.service.history(session.id)[-2].content == "Yes, please create a ticket."

    shown = session.send(f"It's {JANE}")

    draft = session.current()
    assert shown.text.startswith(DRAFT_INTRO) and "Printer toner cartridge jammed" in shown.text
    assert (draft.email, draft.category, draft.priority, draft.version) == (
        JANE,
        "IT",
        "Medium",
        1,
    )
    assert draft.request == UnresolvedRequest(GAP, "unanswered")
    assert session.service.session_view(session.id).email == JANE
    assert session.ticketing.created == []  # nothing is created before confirmation (ticket 07)
    assert len(session.llm.calls) == 2  # classifier and draft writer; the email needs no model


def test_typing_yes_to_the_offer_also_starts_the_draft(retriever: Retriever) -> None:
    llm = ScriptedLLM(
        [intent("knowledge_base_question"), intent("ticket_request", topic="previous_topic")]
    )
    session = Session(llm, retriever)
    session.send(GAP)

    reply = session.send("yes please")

    assert reply.text == ASK_EMAIL
    pending = session.service.session_view(session.id).pending
    assert pending is not None and pending.request == UnresolvedRequest(GAP, "unanswered")


def test_the_draft_writer_gets_the_unresolved_request_but_never_bare_confirmations(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [
            intent("personal_request", "How do I reset my password?"),
            {
                "needs_clarification": False,
                "clarification_labels": [],
                "components": [
                    {
                        "question_part": "Reset my password",
                        "status": "answered",
                        "answer": "Use the self-service portal.",
                        "passage_labels": ["P1"],
                    }
                ],
            },
            intent("ticket_request", topic="previous_topic"),
            intent("ticket_request", topic="previous_topic"),
            proposal("Password reset portal fails", "The portal fails for the employee."),
        ]
    )
    session = Session(llm, retriever)
    session.send("Reset my password for me")
    session.send("I tried the portal and it shows error 403")
    session.send("yes")

    session.send(JANE)

    instructions = llm.instructions[-1]
    assert "Original request: Reset my password for me" in instructions
    assert "I tried the portal and it shows error 403" in instructions
    assert "added later: yes" not in instructions
    draft = session.current()
    assert draft.request is not None and draft.request.follow_ups == (
        "I tried the portal and it shows error 403",
    )


def test_an_email_in_the_request_itself_is_used_without_asking(retriever: Retriever) -> None:
    llm = ScriptedLLM([intent("ticket_request", topic="new_problem"), proposal()])
    session = Session(llm, retriever)

    reply = session.send(f"Please raise a ticket, my toner cartridge is jammed. I'm {JANE}")

    assert reply.text.startswith(DRAFT_INTRO) and session.current().email == JANE


def test_the_email_is_asked_at_most_once_per_session(retriever: Retriever) -> None:
    session = Session(
        ScriptedLLM(
            to_draft(
                intent("draft_cancel"), intent("ticket_request", topic="new_problem"), proposal()
            )
        ),
        retriever,
    )
    drafted(session)
    session.send("cancel that")

    reply = session.send("Please raise a ticket: my monitor flickers")

    assert reply.text.startswith(DRAFT_INTRO)  # no second email question
    asked = [t for t in session.service.history(session.id) if t.content == ASK_EMAIL]
    assert len(asked) == 1


def test_a_bare_request_with_nothing_to_describe_asks_one_question(retriever: Retriever) -> None:
    llm = ScriptedLLM(
        [
            intent("ticket_request", topic="new_problem"),
            proposal(needs_detail=True),
            intent("ticket_request", topic="new_problem"),  # the reply is classified as usual
            proposal("Monitor flickers", "The employee's monitor flickers."),
        ]
    )
    session = Session(llm, retriever)

    reply = session.send(f"raise a ticket please, {JANE}")
    assert reply.text == ASK_DETAIL and session.draft is None

    session.send("My monitor flickers all the time")

    draft = session.current()
    assert draft.title == "Monitor flickers"
    assert draft.request == UnresolvedRequest("My monitor flickers all the time")


def test_an_offer_with_context_never_asks_for_a_description(retriever: Retriever) -> None:
    llm = ScriptedLLM([intent("knowledge_base_question"), proposal(needs_detail=True)])
    session = Session(llm, retriever)  # the model wrongly says there is nothing to describe
    session.send(GAP)
    session.accept()

    reply = session.send(JANE)

    assert reply.text.startswith(DRAFT_INTRO)


# --- the email ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("jane.doe@novatech.c", INVALID_EMAIL),
        (f"{JANE} or jane@other.example", SEVERAL_EMAILS),
    ],
)
def test_a_bad_email_reply_is_explained_and_the_question_stays_open(
    retriever: Retriever, message: str, expected: str
) -> None:
    session = Session(ScriptedLLM([intent("knowledge_base_question")]), retriever)
    session.send(GAP)
    session.accept()

    reply = session.send(message)

    assert reply.text == expected and session.draft is None
    assert session.service.session_view(session.id).pending is not None


def test_a_reply_without_any_email_is_explained(retriever: Retriever) -> None:
    llm = ScriptedLLM([intent("knowledge_base_question"), intent("email_provided")])
    session = Session(llm, retriever)
    session.send(GAP)
    session.accept()

    reply = session.send("it's jane dot doe at novatech")

    assert reply.text == NO_EMAIL_FOUND
    assert session.service.session_view(session.id).pending is not None


def test_changing_the_email_updates_the_draft_as_a_new_version(retriever: Retriever) -> None:
    session = Session(ScriptedLLM(to_draft(intent("email_provided"))), retriever)
    first = drafted(session)

    reply = session.send("Please use jane.doe@other.example instead")

    draft = session.current()
    assert (draft.email, draft.version, draft.draft_id) == (
        "jane.doe@other.example",
        2,
        first.draft_id,
    )
    assert "email" in draft.edited and "jane.doe@other.example" in reply.text
    assert session.service.session_view(session.id).email == "jane.doe@other.example"


# --- editing -----------------------------------------------------------------------------------


def test_a_typed_edit_changes_only_what_was_asked_and_says_so(retriever: Retriever) -> None:
    session = Session(
        ScriptedLLM(
            to_draft(intent("draft_edit"), edit(priority="High", add="It started Monday."))
        ),
        retriever,
    )
    first = drafted(session)

    reply = session.send("make it high priority and add that it started on Monday")

    draft = session.current()
    assert (draft.priority, draft.version, draft.title) == ("High", 2, first.title)
    assert draft.description.startswith(first.description)  # the original wording is kept
    assert draft.description.endswith("Added by the employee: It started Monday.")
    assert reply.text.startswith("I've updated the description, priority → High.")
    assert session.ticketing.created == []


def test_an_unclear_typed_edit_changes_nothing(retriever: Retriever) -> None:
    session = Session(
        ScriptedLLM(to_draft(intent("draft_edit"), edit(understood=False))), retriever
    )
    drafted(session)

    reply = session.send("hmm, change it somehow")

    assert reply.text.startswith(EDIT_UNCLEAR) and session.current().version == 1


def test_draft_card_edits_apply_to_that_version_and_stale_cards_are_refused(
    retriever: Retriever,
) -> None:
    session = Session(ScriptedLLM(to_draft()), retriever)
    first = drafted(session)

    session.service.edit_draft(
        session.id, first.draft_id, first.version, title="Toner jammed in printer 3", category="IT"
    )
    edited = session.current()
    assert (edited.title, edited.version, edited.edited) == (
        "Toner jammed in printer 3",
        2,
        ("title",),
    )

    stale = session.service.edit_draft(session.id, first.draft_id, first.version, title="Old card")

    assert stale.text.startswith(STALE_DRAFT)
    assert session.current() == edited  # never silently overwritten


def test_employee_edits_survive_later_edits(retriever: Retriever) -> None:
    session = Session(ScriptedLLM(to_draft(intent("draft_edit"), edit(priority="Low"))), retriever)
    first = drafted(session)
    session.service.edit_draft(
        session.id, first.draft_id, first.version, title="My own title", category="HR"
    )

    session.send("lower the priority")

    draft = session.current()
    assert (draft.title, draft.category, draft.priority) == ("My own title", "IT", "Low")
    assert set(draft.edited) == {"title", "priority"}


def test_an_ambiguous_category_is_clarified_before_a_draft_is_shown(retriever: Retriever) -> None:
    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            proposal(category="HR", uncertain=True),
            intent("ticket_request"),
            proposal(category="IT"),
        ]
    )
    session = Session(llm, retriever)
    session.send(GAP)
    session.accept()
    reply = session.send(f"It's {JANE}")
    assert session.draft is None
    assert "single issue" in reply.text
    assert session.ticketing.created == []
    session.send("The issue is my printer not working.")
    assert session.current().category == "IT"
    assert not session.current().category_uncertain


def test_typed_category_change_is_refused_without_changing_the_draft(retriever: Retriever) -> None:
    session = Session(ScriptedLLM(to_draft(intent("draft_edit"), edit(category="HR"))), retriever)
    first = drafted(session)
    reply = session.send("Change the category to HR")
    assert "category stays IT" in reply.text
    assert session.current() == first
    assert session.ticketing.created == []


def test_category_cannot_be_changed_through_service_edits(retriever: Retriever) -> None:
    session = Session(ScriptedLLM(to_draft()), retriever)
    first = drafted(session)
    reply = session.service.edit_draft(session.id, first.draft_id, first.version, category="HR")
    assert "category stays IT" in reply.text
    assert session.current() == first


# --- one draft, cancelling and declining -------------------------------------------------------


def test_a_second_ticket_request_shows_the_existing_draft(retriever: Retriever) -> None:
    session = Session(
        ScriptedLLM(to_draft(intent("ticket_request", topic="new_problem"))), retriever
    )
    first = drafted(session)

    reply = session.send("Also raise a ticket for my keyboard")

    assert reply.text.startswith(DRAFT_ALREADY) and session.current() == first


def test_cancelling_discards_the_draft_and_nothing_is_created(retriever: Retriever) -> None:
    session = Session(ScriptedLLM(to_draft()), retriever)
    first = drafted(session)

    reply = session.service.cancel_draft(session.id, first.draft_id, first.version)

    assert reply.text == DRAFT_CANCELLED and session.draft is None
    assert session.ticketing.created == []


def test_a_stale_cancel_is_refused(retriever: Retriever) -> None:
    session = Session(ScriptedLLM(to_draft()), retriever)
    first = drafted(session)
    session.service.edit_draft(session.id, first.draft_id, first.version, priority="High")

    reply = session.service.cancel_draft(session.id, first.draft_id, first.version)

    assert reply.text.startswith(STALE_DRAFT) and session.draft is not None


def test_declining_the_offer_creates_nothing(retriever: Retriever) -> None:
    session = Session(ScriptedLLM([intent("knowledge_base_question")]), retriever)
    session.send(GAP)

    reply = session.service.decline_offer(session.id)

    assert reply.text == OFFER_DECLINED and session.draft is None
    assert not session.service.session_view(session.id).offer_open


def test_offer_buttons_without_an_open_offer_do_nothing(retriever: Retriever) -> None:
    session = Session(ScriptedLLM([intent("small_talk"), "Hello!"]), retriever)
    session.send("hi")

    assert session.accept().text == NO_OPEN_OFFER and session.draft is None


# --- state and privacy -------------------------------------------------------------------------


def test_drafts_survive_checkpoints_and_logs_hold_no_ticket_content(
    retriever: Retriever, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    session = Session(ScriptedLLM(to_draft()), retriever)

    drafted(session)

    assert not [r for r in caplog.records if "unregistered type" in r.getMessage()]
    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == LOGGER_NAME]
    actions = [r.get("ticket_action") for r in records if r["event"] == "turn_completed"]
    assert actions[-2:] == ["email_requested", "draft_created"]
    logged = json.dumps(records)
    assert "jane.doe" not in logged and "toner cartridge is jammed" not in logged


def test_other_peoples_emails_are_removed_from_the_draft(retriever: Retriever) -> None:
    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            proposal(description="Her manager boss@novatech.example asked her to report it."),
        ]
    )
    session = Session(llm, retriever)

    draft = drafted(session)

    assert "boss@novatech.example" not in draft.description
    assert "[email removed]" in draft.description


# --- unit rules --------------------------------------------------------------------------------


def test_emails_are_found_and_checked_by_code() -> None:
    assert emails_in(f"Use {JANE.upper()}. Thanks") == [JANE]
    assert emails_in("no email here, jane at novatech") == []
    assert is_valid_email(JANE) and not is_valid_email("jane@novatech.c")
    assert not is_valid_email("jane doe@novatech.example")


def test_the_draft_manager_versions_changes_and_refuses_stale_ones() -> None:
    draft = new_draft(
        email=JANE,
        title="  Title\nwith   breaks ",
        description="Description",
        category="IT",
        category_uncertain=False,
        request=UnresolvedRequest("q"),
    )
    assert draft.title == "Title with breaks"

    same, changed = apply_changes(draft, DraftChanges(priority="Medium"))
    assert same is draft and changed == ()

    updated, changed = apply_changes(draft, DraftChanges(priority="High"))
    assert (updated.version, changed) == (2, ("priority",))
    assert check_current(updated, draft.draft_id, 2) is updated
    with pytest.raises(StaleDraftError):
        check_current(updated, draft.draft_id, 1)

    assert len(clip("word " * 100, 20, single_line=True)) <= 20


def test_it_drafts_drop_sensitive_asides_and_filler_but_hr_drafts_keep_needed_context() -> None:
    from smartdesk.drafting.generation import tidy_description

    it = tidy_description(
        "The employee's VPN drops every few minutes. They are stressed because of a divorce. "
        "Their doctor advised rest. They have not mentioned any troubleshooting. "
        f"The employee's email is {JANE}.",
        JANE,
        it_ticket=True,
    )
    assert it == "The employee's VPN drops every few minutes."

    hr = tidy_description(
        "Sick leave isn't showing after the employee uploaded a medical certificate.",
        JANE,
        it_ticket=False,
    )
    assert "medical certificate" in hr


def test_a_bare_yes_after_an_offer_always_links_to_the_offered_request(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [intent("knowledge_base_question"), intent("ticket_request", topic="new_problem")]
    )  # the classifier wrongly calls "yes please" a new problem
    session = Session(llm, retriever)
    session.send(GAP)

    session.send("yes please")

    pending = session.service.session_view(session.id).pending
    assert pending is not None and pending.request == UnresolvedRequest(GAP, "unanswered")


# --- review fixes: pending questions never hijack messages; edits are never cut silently ------


def test_cancelling_at_the_description_question_creates_no_draft(retriever: Retriever) -> None:
    llm = ScriptedLLM(
        [
            intent("ticket_request", topic="new_problem"),
            proposal(needs_detail=True),
            intent("draft_cancel"),
        ]
    )
    session = Session(llm, retriever)
    session.send(f"raise a ticket please, {JANE}")

    reply = session.send("never mind, cancel")

    assert reply.text == REQUEST_CANCELLED and session.draft is None
    assert session.service.session_view(session.id).pending is None


def test_an_unrelated_question_at_the_description_question_is_answered_not_drafted(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [
            intent("ticket_request", topic="new_problem"),
            proposal(needs_detail=True),
            intent("small_talk"),
            "Happy to help!",
        ]
    )
    session = Session(llm, retriever)
    session.send(f"raise a ticket please, {JANE}")

    reply = session.send("thanks, actually just saying hi")

    assert reply.text == "Happy to help!" and session.draft is None
    assert session.service.session_view(session.id).pending is None  # the question lapses


def test_an_old_email_question_never_takes_over_a_later_message(retriever: Retriever) -> None:
    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            intent("small_talk"),
            "You're welcome!",
            intent("ticket_request", topic="new_problem"),
            proposal("Shared mailbox access", "The employee can't open a shared mailbox."),
        ]
    )
    session = Session(llm, retriever)
    session.send(GAP)
    session.accept()  # SmartDesk asks for the email
    session.send("thanks")  # an interruption

    session.send(f"I can't open the shared mailbox, I'm {JANE}")

    draft = session.current()  # classified as usual: a new request, not the old answer
    assert draft.email == JANE and draft.request == UnresolvedRequest(
        f"I can't open the shared mailbox, I'm {JANE}"
    )


def test_an_email_given_after_an_interruption_still_completes_the_request(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            intent("small_talk"),
            "You're welcome!",
            intent("email_provided"),
            proposal(),
        ]
    )
    session = Session(llm, retriever)
    session.send(GAP)
    session.accept()
    session.send("thanks")

    session.send(f"my email is {JANE}")

    draft = session.current()
    assert draft.request == UnresolvedRequest(GAP, "unanswered")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"title": "   "}, "A ticket needs a title"),
        ({"description": ""}, "A ticket needs a description"),
        ({"description": "x" * 3001}, "at most 3000 characters"),
        ({"title": "t" * 121}, "at most 120 characters"),
        ({"email": "not-an-email"}, "doesn't look like a complete email"),
    ],
)
def test_card_edits_that_cannot_apply_are_refused_out_loud(
    retriever: Retriever, changes: dict[str, Any], message: str
) -> None:
    session = Session(ScriptedLLM(to_draft()), retriever)
    first = drafted(session)

    reply = session.service.edit_draft(session.id, first.draft_id, first.version, **changes)

    assert message in reply.text and session.current() == first


def test_the_email_can_be_edited_on_the_draft_card(retriever: Retriever) -> None:
    session = Session(ScriptedLLM(to_draft()), retriever)
    first = drafted(session)

    session.service.edit_draft(
        session.id, first.draft_id, first.version, email=" Jane.Doe@Other.Example "
    )

    draft = session.current()
    assert (draft.email, draft.version, "email" in draft.edited) == (
        "jane.doe@other.example",
        2,
        True,
    )


def test_no_second_offer_is_made_while_a_draft_is_open(retriever: Retriever) -> None:
    session = Session(ScriptedLLM(to_draft(intent("knowledge_base_question"))), retriever)
    drafted(session)

    reply = session.send("is there a printer toner cartridge jam guide")

    assert ESCALATION_OFFER_TEXT not in reply.text
    assert not session.service.session_view(session.id).offer_open
    assert session.draft is not None  # the open draft is kept


def test_declining_without_an_open_offer_does_nothing(retriever: Retriever) -> None:
    session = Session(ScriptedLLM([intent("small_talk"), "Hello!"]), retriever)
    session.send("hi")

    assert session.service.decline_offer(session.id).text == NO_OPEN_OFFER


def test_a_sentence_using_the_employees_email_as_a_fact_is_kept() -> None:
    from smartdesk.drafting.generation import tidy_description

    text = f"The employee can't open the shared mailbox {JANE}. The employee's email is {JANE}."

    assert tidy_description(text, JANE, it_ticket=True) == (
        f"The employee can't open the shared mailbox {JANE}."
    )


def test_asking_why_the_email_is_needed_keeps_the_original_request(retriever: Retriever) -> None:
    from smartdesk.drafting.flow import EMAIL_REASON

    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            intent("ticket_request", topic="previous_topic"),
            proposal(),
        ]
    )
    session = Session(llm, retriever)
    session.send(GAP)
    session.accept()

    reply = session.send("why do you need my email?")

    assert reply.text == EMAIL_REASON
    pending = session.service.session_view(session.id).pending
    assert pending is not None and pending.request == UnresolvedRequest(GAP, "unanswered")
    assert session.send(JANE).text.startswith(DRAFT_INTRO)  # the direct reply still works
