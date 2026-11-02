"""The persistent Creation-Request Ledger and reconciliation (ticket 08, ADR-0004, D-24).

Crashes and restarts are simulated by opening a new `SqliteLedger` on the same file, as a new
process would after the old one died.
"""

import sqlite3
import threading
import time
from pathlib import Path

import pytest

from smartdesk.drafting.gate import (
    ConfirmationGate,
    CreationAttempt,
    content_hash,
)
from smartdesk.drafting.ledger import SqliteLedger
from smartdesk.drafting.models import TicketDraft, new_draft
from smartdesk.routing.responders import UnresolvedRequest
from smartdesk.ticketing.mock import InMemoryTicketing
from smartdesk.ticketing.models import CreatedTicket, NewTicket, TicketingError, TicketSummary

JANE = "jane.doe@novatech.example"


class Jira(InMemoryTicketing):
    """The mock adapter with a lost reply and a search index that lags behind creation."""

    def __init__(self) -> None:
        super().__init__()
        self.create_calls = 0
        self.lose_reply = False
        self.hidden_lookups = 0  # how many reference lookups miss a freshly created Ticket
        self.slow_seconds = 0.0

    def create_ticket(self, ticket: NewTicket) -> CreatedTicket:
        self.create_calls += 1
        time.sleep(self.slow_seconds)
        created = super().create_ticket(ticket)
        if self.lose_reply:
            raise TicketingError("uncertain")
        return created

    def find_by_reference(self, reference: str) -> TicketSummary | None:
        if self.hidden_lookups:
            self.hidden_lookups -= 1
            return None
        return super().find_by_reference(reference)


def draft(draft_id: str = "d1", version: int = 1) -> TicketDraft:
    made = new_draft(
        email=JANE,
        title="VPN drops",
        description="The employee's VPN drops every few minutes.",
        category="IT",
        category_uncertain=False,
        request=UnresolvedRequest("vpn drops"),
    )
    return TicketDraft(**{**made.__dict__, "draft_id": draft_id, "version": version})


def attempt(reference: str, draft_id: str = "d1") -> CreationAttempt:
    return CreationAttempt(reference, draft_id, 1, content_hash(draft(draft_id)), "recorded")


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "var" / "ledger" / "creation-requests.sqlite3"


# --- what is stored ----------------------------------------------------------------------------


def test_the_ledger_stores_only_references_states_and_keys(path: Path) -> None:
    gate = ConfirmationGate(Jira(), SqliteLedger(path))

    gate.confirm(draft())

    with sqlite3.connect(path) as db:
        columns = [row[1] for row in db.execute("PRAGMA table_info(creation_attempts)")]
        rows = db.execute("SELECT * FROM creation_attempts").fetchall()
    assert columns == [
        "reference",
        "draft_id",
        "version",
        "content_hash",
        "state",
        "key",
        "url",
        "error_kind",
        "created_at",
        "updated_at",
    ]
    stored = repr(rows)
    assert "created" in stored and "SD-1" in stored
    assert JANE not in stored and "VPN" not in stored  # no email or description


def test_write_ordering_records_before_dispatch(path: Path) -> None:
    ledger = SqliteLedger(path)
    seen: list[str] = []

    class Watching(Jira):
        def create_ticket(self, ticket: NewTicket) -> CreatedTicket:
            seen.extend(a.state for a in ledger.attempts())  # the state while sending
            return super().create_ticket(ticket)

    ConfirmationGate(Watching(), ledger).confirm(draft())

    assert seen == ["dispatched"]  # recorded, then dispatched, before the request went out
    assert [a.state for a in ledger.attempts()] == ["created"]


# --- crashes and restarts ----------------------------------------------------------------------


@pytest.mark.parametrize("left_in", ["recorded", "dispatched"])
def test_attempts_left_in_flight_by_a_crash_become_uncertain_on_restart(
    path: Path, left_in: str
) -> None:
    before_crash = SqliteLedger(path)
    before_crash.claim(attempt("SDR-CRASH"))
    if left_in == "dispatched":
        before_crash.update("SDR-CRASH", state="dispatched")

    after_restart = SqliteLedger(path)  # a new process
    assert after_restart.recover_after_restart() == 1

    recovered = after_restart.get("SDR-CRASH")
    assert recovered is not None and recovered.state == "uncertain"


def test_a_recovered_attempt_is_never_resubmitted(path: Path) -> None:
    crashed = SqliteLedger(path)
    crashed.claim(attempt("SDR-CRASH"))
    crashed.update("SDR-CRASH", state="dispatched")
    restarted = SqliteLedger(path)
    restarted.recover_after_restart()
    jira = Jira()

    result = ConfirmationGate(jira, restarted).confirm(draft())  # the same draft again

    assert result.outcome == "uncertain" and jira.create_calls == 0


def test_startup_reconciliation_resolves_a_recovered_attempt_found_by_reference(
    path: Path,
) -> None:
    jira = Jira()
    jira.lose_reply = True
    jira.hidden_lookups = 1  # the immediate lookup misses it
    first_run = ConfirmationGate(jira, SqliteLedger(path))
    assert first_run.confirm(draft()).outcome == "uncertain"

    restarted = SqliteLedger(path)
    restarted.recover_after_restart()
    resolved = ConfirmationGate(jira, restarted).reconcile_all()

    (stored,) = restarted.attempts()
    assert resolved == 1 and (stored.state, stored.key) == ("created", "SD-1")
    assert jira.create_calls == 1


# --- reconciliation by reference ---------------------------------------------------------------


def test_a_timeout_with_the_ticket_found_immediately_is_created(path: Path) -> None:
    jira = Jira()
    jira.lose_reply = True

    result = ConfirmationGate(jira, SqliteLedger(path)).confirm(draft())

    assert (result.outcome, result.key) == ("created", "SD-1") and jira.create_calls == 1


def test_a_ticket_found_after_a_search_delay_is_resolved_by_checking_again(path: Path) -> None:
    jira = Jira()
    jira.lose_reply = True
    jira.hidden_lookups = 2  # immediate lookup and the first check miss it
    ledger = SqliteLedger(path)
    gate = ConfirmationGate(jira, ledger)
    first = gate.confirm(draft())
    assert first.outcome == "uncertain"

    checked = gate.reconcile(first.reference, lookups=3, wait_seconds=0)

    assert (checked.outcome, checked.key) == ("created", "SD-1")
    assert jira.create_calls == 1


def test_a_ticket_never_found_stays_uncertain_and_locked(path: Path) -> None:
    jira = Jira()
    jira.lose_reply = True
    jira.hidden_lookups = 100  # never visible
    ledger = SqliteLedger(path)
    gate = ConfirmationGate(jira, ledger)
    first = gate.confirm(draft())

    checked = gate.reconcile(first.reference, lookups=3, wait_seconds=0)
    again = gate.confirm(draft())

    assert checked.outcome == "uncertain" and again.outcome == "uncertain"
    assert jira.create_calls == 1  # a negative search never leads to a resubmission


def test_a_failed_lookup_during_reconciliation_keeps_the_attempt_uncertain(path: Path) -> None:
    class Down(Jira):
        def find_by_reference(self, reference: str) -> TicketSummary | None:
            raise TicketingError("unavailable")

    jira = Down()
    jira.lose_reply = True
    gate = ConfirmationGate(jira, SqliteLedger(path))
    first = gate.confirm(draft())

    assert gate.reconcile(first.reference, lookups=2, wait_seconds=0).outcome == "uncertain"


# --- concurrency -------------------------------------------------------------------------------


def test_concurrent_submissions_dispatch_once_within_a_process(path: Path) -> None:
    jira = Jira()
    jira.slow_seconds = 0.2
    gate = ConfirmationGate(jira, SqliteLedger(path))
    results = []

    threads = [
        threading.Thread(target=lambda: results.append(gate.confirm(draft()))) for _ in range(5)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert jira.create_calls == 1
    assert sorted(r.outcome for r in results) == ["created"] + ["in_progress"] * 4


def test_two_processes_sharing_the_ledger_dispatch_once(path: Path) -> None:
    jira = Jira()
    jira.slow_seconds = 0.2
    gates = [ConfirmationGate(jira, SqliteLedger(path)) for _ in range(2)]  # separate ledgers
    results = []

    threads = [
        threading.Thread(target=lambda g=g: results.append(g.confirm(draft()))) for g in gates
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert jira.create_calls == 1
    assert sorted(r.outcome for r in results) == ["created", "in_progress"]


def test_the_database_itself_refuses_a_second_live_attempt_for_a_draft(path: Path) -> None:
    ledger = SqliteLedger(path)
    ledger.claim(attempt("SDR-ONE"))

    with sqlite3.connect(path) as db, pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT INTO creation_attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("SDR-TWO", "d1", 2, "h", "recorded", None, None, None, "t", "t"),
        )


def test_only_a_certain_failure_frees_the_draft(path: Path) -> None:
    class RefusesOnce(Jira):
        refused = False

        def create_ticket(self, ticket: NewTicket) -> CreatedTicket:
            if not self.refused:
                self.refused = True
                self.create_calls += 1
                raise TicketingError("unavailable")  # never sent
            return super().create_ticket(ticket)

    jira = RefusesOnce()
    gate = ConfirmationGate(jira, SqliteLedger(path))

    assert gate.confirm(draft()).outcome == "failed"
    assert gate.confirm(draft()).outcome == "created"
    assert jira.create_calls == 2 and len(jira.created) == 1
