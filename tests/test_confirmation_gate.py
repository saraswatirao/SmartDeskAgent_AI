"""The confirmation gate and Ticket creation (ticket 07), at the Application Service seam.

`CountingTicketing` counts every real create call on the ticketing adapter, so "nothing was
created" is a real check (AC-C10), and it can simulate each failure: never sent, rejected,
rate limited, and "created but the reply was lost".
"""

import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from smartdesk.answering.engine import AnswerEngine
from smartdesk.app.service import ApplicationService, Reply
from smartdesk.drafting.flow import (
    CONFIRM_SHOWN_DRAFT,
    CREATION_UNAVAILABLE,
    FAILED,
    IN_PROGRESS,
    STALE_DRAFT,
)
from smartdesk.drafting.gate import DESCRIPTION_FOOTER, ConfirmationGate, InMemoryLedger
from smartdesk.drafting.models import TicketDraft, new_draft
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder, ScriptedLLM, ScriptedOutput
from smartdesk.retrieval.index import Retriever, build_index, expectations_for, open_index
from smartdesk.routing.responders import UnresolvedRequest
from smartdesk.ticketing.mock import InMemoryTicketing
from smartdesk.ticketing.models import CreatedTicket, NewTicket, TicketingError

FIXTURES = Path(__file__).parent / "fixtures" / "kb"
JANE = "jane.doe@novatech.example"
GAP = "printer toner cartridge jammed"


class CountingTicketing(InMemoryTicketing):
    """The mock adapter, counting create calls and failing on demand."""

    def __init__(self) -> None:
        super().__init__()
        self.create_calls = 0
        self.failures: list[Exception] = []  # raised by the next create calls, in order
        self.lose_reply = False  # create the Ticket, then raise "uncertain" (reply lost)
        self.slow_seconds = 0.0

    def create_ticket(self, ticket: NewTicket) -> CreatedTicket:
        self.create_calls += 1
        time.sleep(self.slow_seconds)
        if self.failures:
            raise self.failures.pop(0)
        created = super().create_ticket(ticket)
        if self.lose_reply:
            raise TicketingError("uncertain", "no reply after sending")
        return created


def intent(name: str, topic: str = "none") -> dict[str, object]:
    return {
        "intent": name,
        "search_query": "",
        "ticket_topic": topic,
        "domain": "none",
        "sub_questions": [],
        "sensitive": False,
    }


def proposal() -> dict[str, object]:
    return {
        "title": "Printer toner cartridge jammed",
        "description": "The employee's printer toner cartridge is jammed.",
        "category": "IT",
        "category_uncertain": False,
        "needs_detail": False,
    }


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    opened = open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=5)
    yield opened
    opened.close()


class Session:
    def __init__(self, retriever: Retriever, *more: ScriptedOutput, ticketing: bool = True) -> None:
        self.llm = ScriptedLLM([intent("knowledge_base_question"), proposal(), *more])
        self.ticketing = CountingTicketing()
        engine = AnswerEngine(self.llm, retriever, min_score=0.2)
        self.service = ApplicationService(
            llm=self.llm,
            answers=engine,
            ticketing=self.ticketing if ticketing else None,
            ticketing_mode="mock",
            recheck_wait_seconds=0,
        )
        self.id = self.service.start_session()
        self.service.send_message(self.id, GAP)
        self.service.accept_offer(self.id)
        self.service.send_message(self.id, JANE)  # the draft is now shown

    @property
    def draft(self) -> TicketDraft | None:
        return self.service.session_view(self.id).draft

    def current(self) -> TicketDraft:
        assert self.draft is not None
        return self.draft

    def confirm(self, draft: TicketDraft | None = None) -> Reply:
        d = draft or self.current()
        return self.service.confirm_draft(self.id, d.draft_id, d.version)

    def send(self, text: str) -> Reply:
        return self.service.send_message(self.id, text)


# --- only an explicit confirmation of the current draft creates a Ticket ------------------------


def test_drafting_alone_creates_nothing(retriever: Retriever) -> None:
    session = Session(retriever)

    assert session.draft is not None and session.ticketing.create_calls == 0


def test_the_confirm_button_creates_the_ticket_once_and_reports_its_key(
    retriever: Retriever,
) -> None:
    session = Session(retriever)
    draft = session.current()

    reply = session.confirm()

    assert session.ticketing.create_calls == 1
    sent = session.ticketing.created[0]
    assert (sent.email, sent.summary, sent.category, sent.priority) == (
        JANE,
        draft.title,
        "IT",
        "Medium",
    )
    assert sent.description.endswith(DESCRIPTION_FOOTER)
    assert sent.reference.startswith("SDR-") and sent.reference in reply.text
    assert "SD-1" in reply.text and "https://mock.invalid/browse/SD-1" in reply.text
    view = session.service.session_view(session.id)
    assert view.draft is None and view.ticket_result is not None
    assert (view.ticket_result.status, view.ticket_result.key) == ("created", "SD-1")


def test_typing_a_confirmation_right_after_the_draft_creates_it(retriever: Retriever) -> None:
    session = Session(retriever, intent("draft_confirm"))

    session.send("yes, submit it")

    assert session.ticketing.create_calls == 1


def test_a_typed_yes_after_an_interruption_only_shows_the_draft_again(
    retriever: Retriever,
) -> None:
    session = Session(
        retriever,
        intent("small_talk"),
        "You're welcome!",
        intent("draft_confirm"),
        intent("draft_confirm"),
    )
    session.send("thanks")  # an interruption: the draft is no longer what SmartDesk last showed

    reply = session.send("yes")

    assert reply.text.startswith(CONFIRM_SHOWN_DRAFT) and session.ticketing.create_calls == 0
    session.send("yes, create it")
    assert session.ticketing.create_calls == 1


def test_yes_but_with_a_change_edits_and_needs_a_new_confirmation(retriever: Retriever) -> None:
    edit = {
        "title": "",
        "add_to_description": "",
        "replace_description": "",
        "category": "unchanged",
        "priority": "High",
        "understood": True,
    }
    session = Session(retriever, intent("draft_edit"), edit)
    first = session.current()

    session.send("yes, but make it urgent")

    assert session.ticketing.create_calls == 0
    updated = session.current()
    assert (updated.version, updated.priority) == (2, "High")
    stale = session.confirm(first)  # the card the Employee saw before the edit
    assert stale.text.startswith(STALE_DRAFT) and session.ticketing.create_calls == 0
    session.confirm(updated)
    assert session.ticketing.created[0].priority == "High"


# --- duplicates and stale confirmations --------------------------------------------------------


def test_double_clicks_and_repeated_confirmations_create_one_ticket(retriever: Retriever) -> None:
    session = Session(retriever, intent("draft_confirm"))
    draft = session.current()

    session.confirm(draft)
    session.confirm(draft)  # double click on the same card
    session.send("yes, submit it")  # and a typed repeat

    assert session.ticketing.create_calls == 1


def test_concurrent_confirmations_of_one_version_dispatch_once() -> None:
    ticketing = CountingTicketing()
    ticketing.slow_seconds = 0.2
    gate = ConfirmationGate(ticketing, InMemoryLedger())
    draft = _draft()
    results = []

    threads = [
        threading.Thread(target=lambda: results.append(gate.confirm(draft))) for _ in range(5)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert ticketing.create_calls == 1
    assert sorted(r.outcome for r in results) == ["created"] + ["in_progress"] * 4
    assert gate.confirm(draft).outcome == "already_created" and ticketing.create_calls == 1


def test_a_cancelled_or_changed_draft_cannot_be_confirmed(retriever: Retriever) -> None:
    session = Session(retriever, intent("email_provided"))
    first = session.current()
    session.send("please use jane.doe@other.example instead")  # a new version

    assert session.confirm(first).text.startswith(STALE_DRAFT)
    current = session.current()
    session.service.cancel_draft(session.id, current.draft_id, current.version)
    session.confirm(current)

    assert session.ticketing.create_calls == 0


def test_without_ticketing_nothing_can_be_created(retriever: Retriever) -> None:
    session = Session(retriever, ticketing=False)

    assert session.confirm().text == CREATION_UNAVAILABLE
    assert session.ticketing.create_calls == 0 and session.draft is not None


# --- failures: honest feedback, the draft kept, no automatic retry ---------------------------


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (TicketingError("unavailable"), FAILED["unavailable"]),
        (TicketingError("rejected"), FAILED["rejected"]),
        (TicketingError("authentication"), FAILED["authentication"]),
        (TicketingError("rate_limited", retry_after=30), FAILED["rate_limited"].format(wait=30)),
    ],
)
def test_a_failed_create_keeps_the_draft_and_can_be_confirmed_again(
    retriever: Retriever, failure: TicketingError, message: str
) -> None:
    session = Session(retriever)
    session.ticketing.failures = [failure]

    reply = session.confirm()

    assert reply.text.startswith(message) and session.draft is not None
    assert session.ticketing.created == [] and session.ticketing.create_calls == 1
    session.confirm()  # certainly not created before, so the Employee may try again
    assert session.ticketing.create_calls == 2 and len(session.ticketing.created) == 1


def test_an_unknown_outcome_found_by_reference_is_reported_as_created(
    retriever: Retriever,
) -> None:
    session = Session(retriever)
    session.ticketing.lose_reply = True  # Jira created it, but the reply was lost

    reply = session.confirm()

    assert "SD-1" in reply.text and session.ticketing.create_calls == 1
    result = session.service.session_view(session.id).ticket_result
    assert result is not None and (result.status, result.key) == ("created", "SD-1")


@pytest.mark.parametrize(
    "failure", [TicketingError("uncertain"), RuntimeError("unexpected adapter bug")]
)
def test_an_unknown_outcome_not_found_stays_locked_and_is_never_retried(
    retriever: Retriever, failure: Exception
) -> None:
    session = Session(retriever, intent("draft_confirm"))
    draft = session.current()
    session.ticketing.failures = [failure]

    reply = session.confirm(draft)

    assert "couldn't confirm that it was created" in reply.text
    assert "please don't submit it again" in reply.text
    result = session.service.session_view(session.id).ticket_result
    assert result is not None and result.status == "uncertain" and result.key is None
    assert result.reference in reply.text
    assert session.draft is None  # locked: it can't be edited and confirmed into a duplicate
    session.confirm(draft)
    session.send("yes, submit it")
    assert session.ticketing.create_calls == 1  # never resubmitted


def test_the_gate_reports_an_in_flight_attempt_instead_of_sending_again() -> None:
    ticketing = CountingTicketing()
    ledger = InMemoryLedger()
    gate = ConfirmationGate(ticketing, ledger)
    draft = _draft()
    ticketing.slow_seconds = 0.3
    first = threading.Thread(target=gate.confirm, args=(draft,))
    first.start()
    time.sleep(0.05)

    assert gate.confirm(draft).outcome == "in_progress"
    first.join()
    assert ticketing.create_calls == 1


def test_the_ledger_records_no_email_description_or_conversation() -> None:
    ledger = InMemoryLedger()
    ConfirmationGate(CountingTicketing(), ledger).confirm(_draft())

    (attempt,) = ledger.attempts()
    printed = repr(attempt)
    assert attempt.state == "created" and attempt.key == "SD-1"
    assert JANE not in printed and "toner" not in printed.lower()


def test_in_progress_wording_asks_the_employee_to_wait() -> None:
    assert "rather than confirming again" in IN_PROGRESS


# --- the only creation path (AC-C1, AC-C10) ----------------------------------------------------


def test_only_the_confirmation_gate_calls_ticket_creation() -> None:
    source = Path(__file__).parents[1] / "src" / "smartdesk"
    callers = {
        path.relative_to(source).as_posix()
        for path in source.rglob("*.py")
        if ".create_ticket(" in path.read_text(encoding="utf-8")
    }

    assert callers == {"drafting/gate.py"}


def _draft() -> TicketDraft:
    return new_draft(
        email=JANE,
        title="Printer toner cartridge jammed",
        description="The employee's printer toner cartridge is jammed.",
        category="IT",
        category_uncertain=False,
        request=UnresolvedRequest(GAP, "unanswered"),
    )


# --- review fixes ------------------------------------------------------------------------------


def test_the_suite_gate_catches_a_create_outside_the_confirmation_gate(
    no_unauthorised_ticket_creation: list[str],
) -> None:
    InMemoryTicketing().create_ticket(_draft_ticket())  # straight past the gate

    assert no_unauthorised_ticket_creation == ["InMemoryTicketing"]
    no_unauthorised_ticket_creation.clear()  # caught as intended; let this test pass


def _draft_ticket() -> NewTicket:
    return NewTicket(JANE, "Title", "Description", "IT", "Medium", "SDR-TEST")


def test_a_lookup_that_crashes_leaves_the_attempt_uncertain_not_stuck() -> None:
    class BrokenLookup(CountingTicketing):
        def find_by_reference(self, reference: str):  # type: ignore[no-untyped-def]
            raise KeyError("odd response")

    ticketing = BrokenLookup()
    ticketing.failures = [TicketingError("uncertain")]
    ledger = InMemoryLedger()
    gate = ConfirmationGate(ticketing, ledger)

    assert gate.confirm(_draft()).outcome == "uncertain"
    assert [a.state for a in ledger.attempts()] == ["uncertain"]


def test_a_ledger_failure_before_sending_frees_the_draft_for_another_confirmation() -> None:
    class FlakyLedger(InMemoryLedger):
        fail_next_dispatch = True

        def update(self, reference: str, **changes: object):  # type: ignore[no-untyped-def]
            if changes.get("state") == "dispatched" and self.fail_next_dispatch:
                self.fail_next_dispatch = False
                raise OSError("disk full")
            return super().update(reference, **changes)

    ticketing = CountingTicketing()
    gate = ConfirmationGate(ticketing, FlakyLedger())
    draft = _draft()

    assert gate.confirm(draft).outcome == "failed" and ticketing.create_calls == 0
    assert gate.confirm(draft).outcome == "created" and ticketing.create_calls == 1


def test_one_draft_can_never_become_two_tickets_even_across_versions() -> None:
    from dataclasses import replace

    ticketing = CountingTicketing()
    gate = ConfirmationGate(ticketing, InMemoryLedger())
    draft = _draft()
    gate.confirm(draft)

    newer = replace(draft, version=2, priority="High")  # e.g. a racing edit of the same draft

    assert gate.confirm(newer).outcome == "already_created" and ticketing.create_calls == 1


@pytest.mark.parametrize("kind", ["permission", "misconfigured"])
def test_every_certain_failure_kind_has_honest_wording(retriever: Retriever, kind: str) -> None:
    session = Session(retriever)
    session.ticketing.failures = [TicketingError(kind)]  # type: ignore[arg-type]

    reply = session.confirm()

    assert reply.text.startswith(FAILED[kind]) and session.draft is not None


def test_typing_yes_after_a_failed_create_retries_the_shown_draft(retriever: Retriever) -> None:
    session = Session(retriever, intent("draft_confirm"))
    session.ticketing.failures = [TicketingError("unavailable")]
    session.confirm()  # fails; the reply shows the kept draft again

    session.send("yes, please try again")

    assert session.ticketing.create_calls == 2 and len(session.ticketing.created) == 1


def test_confirming_again_after_success_names_the_existing_ticket(retriever: Retriever) -> None:
    session = Session(retriever)
    draft = session.current()
    session.confirm(draft)

    reply = session.confirm(draft)

    assert "already submitted" in reply.text and "SD-1" in reply.text
    assert session.ticketing.create_calls == 1


def test_the_uncertain_message_promises_nothing_that_does_not_happen(
    retriever: Retriever,
) -> None:
    session = Session(retriever)
    session.ticketing.failures = [TicketingError("uncertain")]

    reply = session.confirm()

    assert "will check again later" not in reply.text  # nothing checks on its own
    assert "quote it" in reply.text and "ask me to check again" in reply.text  # ticket 08


def test_the_ticketing_mode_is_never_none_when_an_adapter_is_present() -> None:
    llm = ScriptedLLM([])
    assert ApplicationService(llm=llm, ticketing=InMemoryTicketing()).ticketing_mode == "mock"
    assert ApplicationService(llm=llm).ticketing_mode == "none"


# --- "Check again" on an uncertain ticket (ticket 08) -----------------------------------------


class LaggingSearch(CountingTicketing):
    hidden_lookups = 0

    def find_by_reference(self, reference: str):  # type: ignore[no-untyped-def]
        if self.hidden_lookups:
            self.hidden_lookups -= 1
            return None
        return super().find_by_reference(reference)


def test_checking_again_finds_a_ticket_that_search_showed_late(retriever: Retriever) -> None:
    from smartdesk.drafting.flow import FOUND_AFTER_CHECK

    session = Session(retriever)
    session.ticketing = lagging = LaggingSearch()
    session.service = ApplicationService(
        llm=ScriptedLLM([intent("knowledge_base_question"), proposal()]),
        answers=AnswerEngine(ScriptedLLM([]), retriever, min_score=0.2),
        ticketing=lagging,
        ticketing_mode="mock",
        recheck_wait_seconds=0,
    )
    session.id = session.service.start_session()
    session.service.send_message(session.id, GAP)
    session.service.accept_offer(session.id)
    session.service.send_message(session.id, JANE)
    lagging.lose_reply = True
    lagging.hidden_lookups = 1  # the immediate lookup misses it
    assert "couldn't confirm" in session.confirm().text

    reply = session.service.check_ticket(session.id)

    assert reply.text.startswith(FOUND_AFTER_CHECK.split("{")[0]) and "SD-1" in reply.text
    result = session.service.session_view(session.id).ticket_result
    assert result is not None and (result.status, result.key) == ("created", "SD-1")
    assert lagging.create_calls == 1


def test_checking_again_without_finding_it_keeps_it_locked(retriever: Retriever) -> None:
    from smartdesk.drafting.flow import NOTHING_TO_CHECK, STILL_UNCERTAIN

    session = Session(retriever)
    assert session.service.check_ticket(session.id).text == NOTHING_TO_CHECK
    session.ticketing.failures = [TicketingError("uncertain")]  # never created
    session.confirm()

    reply = session.service.check_ticket(session.id)

    result = session.service.session_view(session.id).ticket_result
    assert result is not None and result.status == "uncertain"
    assert reply.text == STILL_UNCERTAIN.format(reference=result.reference)
    assert session.ticketing.create_calls == 1


def test_typing_check_again_works_like_the_button(retriever: Retriever) -> None:
    from smartdesk.drafting.flow import STILL_UNCERTAIN

    session = Session(
        retriever,
        {
            "intent": "status_check",
            "search_query": "",
            "ticket_topic": "none",
            "domain": "none",
            "sub_questions": [],
            "sensitive": False,
        },
    )
    session.ticketing.failures = [TicketingError("uncertain")]
    session.confirm()
    result = session.service.session_view(session.id).ticket_result
    assert result is not None

    reply = session.send("can you check again whether it was created?")

    assert reply.text == STILL_UNCERTAIN.format(reference=result.reference)
    assert session.ticketing.create_calls == 1


def test_a_created_ticket_is_reported_even_if_the_ledger_write_fails() -> None:
    class StuckLedger(InMemoryLedger):
        def update(self, reference: str, **changes: object):  # type: ignore[no-untyped-def]
            if changes.get("state") == "created":
                raise OSError("database is locked")
            return super().update(reference, **changes)

    ticketing = CountingTicketing()
    result = ConfirmationGate(ticketing, StuckLedger()).confirm(_draft())

    assert (result.outcome, result.key) == ("created", "SD-1") and ticketing.create_calls == 1


def test_startup_reconciliation_stops_when_the_ticketing_system_is_down() -> None:
    class Down(CountingTicketing):
        lookups = 0

        def find_by_reference(self, reference: str):  # type: ignore[no-untyped-def]
            self.lookups += 1
            raise TicketingError("unavailable")

    ticketing = Down()
    ledger = InMemoryLedger()
    gate = ConfirmationGate(ticketing, ledger)
    for n in range(3):
        ticketing.failures = [TicketingError("uncertain")]
        gate.confirm(TicketDraft(**{**_draft().__dict__, "draft_id": f"d{n}"}))
    ticketing.lookups = 0

    assert gate.reconcile_all() == 0 and ticketing.lookups == 1
