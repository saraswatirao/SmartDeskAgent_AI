"""The ticketing contract (ticket 04, ADR-0001 V3-V9), run against every adapter.

The in-memory mock always runs (including in CI). The live Jira run happens only on demand:

    SMARTDESK_LIVE_JIRA=1 uv run pytest tests/test_ticketing_contract.py -s

To re-check an earlier live run read-only (no new Tickets, no status changes, no comments),
also set SMARTDESK_LIVE_JIRA_REUSE to that run's ID from `var/jira-validation/run-<ID>.json`.

A live run creates 5 clearly labelled fictional Tasks in the configured project (run-unique
`@novatech.example` emails, titles starting "[SmartDesk validation]") and records their keys in
`var/jira-validation/`. It never deletes anything. The Support Team's actions (moving a Ticket,
adding comments) are simulated here only; SmartDesk's interface can't do them.
"""

import json
import os
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import pytest
from pydantic import SecretStr

from smartdesk.config import load_settings
from smartdesk.ticketing.jira import JiraTicketing, adf
from smartdesk.ticketing.jira_client import JiraClient
from smartdesk.ticketing.mock import InMemoryTicketing
from smartdesk.ticketing.models import (
    CreatedTicket,
    NewTicket,
    Ticketing,
    TicketingError,
    TicketSummary,
)

LIVE = os.environ.get("SMARTDESK_LIVE_JIRA") == "1"
REUSE = os.environ.get("SMARTDESK_LIVE_JIRA_REUSE", "").strip()
RECORDS = Path(__file__).resolve().parents[1] / "var" / "jira-validation"
MARKED = "[Employee update] We've booked a replacement laptop for you."


class SupportDesk(Protocol):
    """What a Support Team member does in Jira, simulated for the contract tests."""

    def set_status(self, key: str, status: str) -> None: ...

    def add_comment(self, key: str, body: str) -> None: ...


class JiraSupportDesk:
    def __init__(self, client: JiraClient) -> None:
        self._client = client

    def set_status(self, key: str, status: str) -> None:
        transitions = self._client.get(f"/rest/api/3/issue/{key}/transitions")["transitions"]
        target = next(t for t in transitions if t["to"]["name"] == status)
        self._client.post(
            f"/rest/api/3/issue/{key}/transitions", {"transition": {"id": target["id"]}}
        )

    def add_comment(self, key: str, body: str) -> None:
        self._client.post(f"/rest/api/3/issue/{key}/comment", {"body": adf(body)})


class ReadOnlyDesk:
    """Used when re-checking an earlier live run: any write to Jira fails the test."""

    def set_status(self, key: str, status: str) -> None:
        raise AssertionError("read-only re-check must not change a status")

    def add_comment(self, key: str, body: str) -> None:
        raise AssertionError("read-only re-check must not add comments")


@dataclass
class Seeded:
    name: str
    ticketing: Ticketing
    desk: SupportDesk
    jane: str  # the Employee with three Tickets
    decoys: tuple[str, str]  # look-alike addresses with one Ticket each
    nobody: str  # an Employee with no Tickets
    jane_tickets: list[CreatedTicket] = field(default_factory=list)
    decoy_tickets: list[CreatedTicket] = field(default_factory=list)
    references: dict[str, str] = field(default_factory=dict)  # key -> SmartDesk Reference
    notes: dict[str, Any] = field(default_factory=dict)
    reused: bool = False  # an earlier live run, re-checked read-only


def _new(email: str, title: str, category: Any, priority: Any, reference: str) -> NewTicket:
    return NewTicket(
        email=email,
        summary=f"[SmartDesk validation] {title}",
        description=(
            "Fictional test Ticket created by SmartDesk's Jira contract tests (ADR-0001).\n\n"
            "Not a real request. Safe to keep or delete by hand."
        ),
        category=category,
        priority=priority,
        reference=reference,
    )


def _wait_for(check: Callable[[], bool], timeout: float) -> float | None:
    """Seconds until `check()` passed, or None on timeout (search indexing is not instant)."""
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        if check():
            return round(time.monotonic() - started, 1)
        time.sleep(1)
    return None


def _all_pages(ticketing: Ticketing, email: str, page_size: int) -> list[TicketSummary]:
    tickets: list[TicketSummary] = []
    page: str | None = None
    for _ in range(50):
        result = ticketing.find_by_email(email, page=page, page_size=page_size)
        tickets += result.tickets
        page = result.next_page
        if page is None:
            return tickets
    raise AssertionError("pagination did not end")


def _people(seeded_name: str, run: str) -> dict[str, Any]:
    return {
        "jane": f"jane.doe.{run}@novatech.example",
        "decoys": (f"ajane.doe.{run}@novatech.example", f"jane.doe.{run}@other.example"),
        "nobody": f"nobody.{run}@novatech.example",
    }


def _seed(name: str, ticketing: Ticketing, desk: SupportDesk, run: str) -> Seeded:
    seeded = Seeded(name, ticketing, desk, **_people(name, run))
    plan = [
        (seeded.jane, "VPN disconnects every few minutes", "IT", "High"),
        (seeded.jane, "Laptop will not start before a client demo", "IT", "Critical"),
        (seeded.jane, "Question about downloading payslips", "HR", "Low"),
        (seeded.decoys[0], "Decoy: look-alike local part", "IT", "Medium"),
        (seeded.decoys[1], "Decoy: same name, different domain", "IT", "Medium"),
    ]
    for n, (email, title, category, priority) in enumerate(plan, start=1):
        reference = f"SDR-{run}-{n}"
        created = ticketing.create_ticket(_new(email, title, category, priority, reference))
        seeded.references[created.key] = reference
        (seeded.jane_tickets if email == seeded.jane else seeded.decoy_tickets).append(created)
    return seeded


def _reuse(ticketing: Ticketing, desk: SupportDesk, base_url: str, run: str) -> Seeded:
    """An earlier live run's Tickets, rebuilt from its record without touching Jira."""
    record = json.loads((RECORDS / f"run-{run}.json").read_text(encoding="utf-8"))
    seeded = Seeded("jira", ticketing, desk, **_people("jira", run), reused=True)
    keys = [*record["jane_tickets"], *record["decoy_tickets"]]
    for n, key in enumerate(keys, start=1):
        created = CreatedTicket(key, f"{base_url}/browse/{key}")
        seeded.references[key] = f"SDR-{run}-{n}"
        target = seeded.jane_tickets if n <= len(record["jane_tickets"]) else seeded.decoy_tickets
        target.append(created)
    return seeded


LIVE_ONLY = pytest.mark.skipif(
    not LIVE, reason="live Jira run is on demand: set SMARTDESK_LIVE_JIRA=1"
)


@pytest.fixture(scope="module", params=["mock", pytest.param("jira", marks=LIVE_ONLY)])
def seeded(request: pytest.FixtureRequest) -> Iterator[Seeded]:
    if request.param == "mock":
        mock = InMemoryTicketing()
        yield _seed("mock", mock, mock, "mock")
        return

    jira = load_settings(check_provider=False).jira()
    client = JiraClient(jira)
    try:
        ticketing = JiraTicketing.connect(client, jira.project_key)
        if REUSE:
            yield _reuse(ticketing, ReadOnlyDesk(), jira.base_url, REUSE)
            return
        yield from _live_run(ticketing, JiraSupportDesk(client))
    finally:
        client.close()


def _live_run(ticketing: JiraTicketing, desk: SupportDesk) -> Iterator[Seeded]:
    run = datetime.now(UTC).strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:4]
    seeded = Seeded("jira", ticketing, desk, **_people("jira", run))
    started = time.monotonic()
    try:
        seeded = _seed("jira", ticketing, desk, run)
        seeded.notes["create_seconds"] = round(time.monotonic() - started, 1)
        last = seeded.decoy_tickets[-1].key
        seeded.notes["reference_search_delay_seconds"] = _wait_for(
            lambda: ticketing.find_by_reference(seeded.references[last]) is not None, 120
        )
        seeded.notes["email_search_delay_seconds"] = _wait_for(
            lambda: len(_all_pages(ticketing, seeded.jane, 20)) == 3, 120
        )
        yield seeded
    finally:  # record whatever was created, even if seeding failed part-way
        RECORDS.mkdir(parents=True, exist_ok=True)
        record = {
            "run": run,
            "jane_tickets": [t.key for t in seeded.jane_tickets],
            "decoy_tickets": [t.key for t in seeded.decoy_tickets],
            "notes": seeded.notes,
        }
        (RECORDS / f"run-{run}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(f"\nLive Jira validation record: {json.dumps(record)}")


# --- V3: create ------------------------------------------------------------------------------


def test_creating_a_ticket_returns_a_key_and_a_link(seeded: Seeded) -> None:
    for ticket in seeded.jane_tickets:
        assert ticket.key.startswith("SD-")
        assert ticket.url.endswith(f"/browse/{ticket.key}")


def test_created_fields_are_read_back(seeded: Seeded) -> None:
    vpn, laptop, payslips = seeded.jane_tickets

    details = [seeded.ticketing.get_ticket(t.key, seeded.jane) for t in (vpn, laptop, payslips)]

    assert [(d.category, d.priority) for d in details if d] == [
        ("IT", "High"),
        ("IT", "Critical"),  # stored as Jira "Highest"
        ("HR", "Low"),
    ]
    assert all(d and d.title.startswith("[SmartDesk validation]") for d in details)


# --- V4: exact email match -------------------------------------------------------------------


def test_an_email_search_returns_only_that_employees_tickets(seeded: Seeded) -> None:
    found = _all_pages(seeded.ticketing, seeded.jane, 20)

    assert {t.key for t in found} == {t.key for t in seeded.jane_tickets}


def test_email_matching_ignores_case_and_surrounding_spaces(seeded: Seeded) -> None:
    shouted = f"  {seeded.jane.upper()} "

    found = _all_pages(seeded.ticketing, shouted, 20)

    assert {t.key for t in found} == {t.key for t in seeded.jane_tickets}
    assert seeded.ticketing.get_ticket(seeded.jane_tickets[0].key, shouted) is not None


def test_look_alike_addresses_never_match_each_other(seeded: Seeded) -> None:
    for email, own in zip(seeded.decoys, seeded.decoy_tickets, strict=True):
        assert [t.key for t in _all_pages(seeded.ticketing, email, 20)] == [own.key]
    partial = seeded.jane.split("@")[0]  # the local part alone
    assert _all_pages(seeded.ticketing, partial, 20) == []


# --- V5: several Tickets and pagination ------------------------------------------------------


def test_paging_one_at_a_time_returns_every_ticket_exactly_once(seeded: Seeded) -> None:
    found = _all_pages(seeded.ticketing, seeded.jane, 1)

    keys = [t.key for t in found]
    assert len(keys) == len(set(keys)) == 3
    assert set(keys) == {t.key for t in seeded.jane_tickets}
    assert all(t.title and t.status and t.updated and t.url for t in found)
    assert [t.updated for t in found] == sorted((t.updated for t in found), reverse=True)


# --- V6: no Tickets --------------------------------------------------------------------------


def test_an_employee_with_no_tickets_gets_an_empty_result(seeded: Seeded) -> None:
    page = seeded.ticketing.find_by_email(seeded.nobody)

    assert page.tickets == () and page.next_page is None


# --- reading needs the owner's email ----------------------------------------------------------


def test_another_employee_cannot_read_a_ticket_by_its_key(seeded: Seeded) -> None:
    key = seeded.jane_tickets[0].key

    assert seeded.ticketing.get_ticket(key, seeded.decoys[0]) is None
    assert seeded.ticketing.get_employee_updates(key, seeded.decoys[1]) is None


def test_an_unknown_key_is_not_found(seeded: Seeded) -> None:
    assert seeded.ticketing.get_ticket("SD-999999", seeded.jane) is None


# --- V7: status ------------------------------------------------------------------------------


def test_a_status_change_in_the_platform_is_read_back(seeded: Seeded) -> None:
    key = seeded.jane_tickets[0].key

    if not seeded.reused:  # a reused run was moved to In Progress when it was created
        seeded.desk.set_status(key, "In Progress")

    details = seeded.ticketing.get_ticket(key, seeded.jane)
    assert details is not None
    assert (details.status, details.status_category) == ("In Progress", "indeterminate")


# --- V8: Employee-Visible Updates ------------------------------------------------------------


def test_only_comments_marked_for_the_employee_are_returned(seeded: Seeded) -> None:
    key = seeded.jane_tickets[1].key
    if not seeded.reused:  # a reused run already has these comments
        seeded.desk.add_comment(key, "Internal note: check the device warranty first.")
        seeded.desk.add_comment(key, MARKED)
        seeded.desk.add_comment(key, "employee update without the brackets is not a marker")

    updates = seeded.ticketing.get_employee_updates(key, seeded.jane)

    assert updates is not None
    assert [u.text for u in updates] == ["We've booked a replacement laptop for you."]
    assert all(u.created.tzinfo is not None for u in updates)


# --- V9: SmartDesk Reference and failure signals ---------------------------------------------


def test_a_smartdesk_reference_is_stored_and_found(seeded: Seeded) -> None:
    for ticket in [*seeded.jane_tickets, *seeded.decoy_tickets]:
        found = seeded.ticketing.find_by_reference(seeded.references[ticket.key])
        assert found is not None and found.key == ticket.key
    unknown = seeded.references[seeded.jane_tickets[0].key] + "0"
    assert seeded.ticketing.find_by_reference(unknown) is None


# --- mock-only: Support Team actions the live Jira suite doesn't perform ----------------------


def test_restricted_comments_are_hidden_even_with_the_marker() -> None:
    mock = InMemoryTicketing()
    created = mock.create_ticket(_new("jane@novatech.example", "Restricted", "IT", "Low", "R-1"))
    mock.add_comment(created.key, "[Employee update] Internal only.", restricted=True)

    assert mock.get_employee_updates(created.key, "jane@novatech.example") == ()


def test_a_hand_made_ticket_is_found_whatever_its_email_formatting() -> None:
    mock = InMemoryTicketing()
    created = mock.add_external_ticket("  Jane.Doe@NovaTech.Example ", "Typed in by hand")

    page = mock.find_by_email("jane.doe@novatech.example")

    assert [t.key for t in page.tickets] == [created.key]
    assert mock.get_ticket(created.key, "JANE.DOE@novatech.example") is not None


# --- live-only failure signals ----------------------------------------------------------------


@LIVE_ONLY
def test_live_failure_signals_are_clear() -> None:
    jira = load_settings(check_provider=False).jira()
    unknown_client = JiraClient(jira)
    bad_client = JiraClient(replace(jira, api_token=SecretStr("deliberately-wrong-token")))
    try:
        with pytest.raises(TicketingError) as unknown:
            JiraTicketing.connect(unknown_client, "NOPE9")
        assert unknown.value.kind == "misconfigured"

        with pytest.raises(TicketingError) as auth:
            JiraTicketing.connect(bad_client, jira.project_key)
        assert auth.value.kind == "authentication"
        assert "deliberately-wrong-token" not in str(auth.value)
    finally:
        unknown_client.close()
        bad_client.close()
