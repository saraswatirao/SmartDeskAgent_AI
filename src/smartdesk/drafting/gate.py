"""The confirmation gate: the only code that creates Tickets (ADR-0002, ADR-0004, D-23, D-24).

`ConfirmationGate.confirm` is called only after the Employee explicitly confirmed the current
draft version (button or typed, ticket 07). It:

1. claims the draft version in the creation ledger, atomically, before anything is sent, so a
   double click, a repeated "yes" or a refresh can never dispatch a second create;
2. sends one create request carrying a new SmartDesk Reference;
3. records the outcome. A failure that certainly created nothing (never sent, or refused by
   Jira) frees the version for another confirmation. An unknown outcome is looked up once by
   SmartDesk Reference; if that doesn't find the Ticket, the attempt stays **uncertain and
   locked**: it is never retried automatically, only looked up again (`reconcile`).

Success is reported only with a confirmed Ticket key. The ledger stores no email, description
or conversation content: only the reference, draft ID and version, a content hash, the state,
the key and link, and timestamps.
"""

import hashlib
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Literal, Protocol

from smartdesk.drafting.models import TicketDraft
from smartdesk.observability import tracing
from smartdesk.observability.logging import log_event
from smartdesk.ticketing.models import (
    NewTicket,
    Ticketing,
    TicketingError,
    TicketingErrorKind,
)

AttemptState = Literal["recorded", "dispatched", "created", "failed", "uncertain"]
# States after which another confirmation of the same draft version may dispatch again: the
# earlier attempt certainly created nothing.
RETRYABLE: frozenset[AttemptState] = frozenset({"failed"})

DESCRIPTION_FOOTER = (
    "Created by SmartDesk on behalf of the employee after they confirmed this draft."
)


def new_reference() -> str:
    return "SDR-" + uuid.uuid4().hex[:12].upper()


def content_hash(draft: TicketDraft) -> str:
    """A fingerprint of what was confirmed (never used as the idempotency key, ADR-0004)."""
    parts = (draft.email, draft.title, draft.description, draft.category, draft.priority)
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CreationAttempt:
    reference: str
    draft_id: str
    version: int
    content_hash: str
    state: AttemptState
    key: str | None = None
    url: str | None = None
    error_kind: TicketingErrorKind | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class CreationLedger(Protocol):
    """Where creation attempts are recorded (ADR-0004): `InMemoryLedger` or the persistent
    `drafting.ledger.SqliteLedger`."""

    def claim(self, attempt: CreationAttempt) -> CreationAttempt | None:
        """Record `attempt` for its draft version, or return the existing attempt that blocks
        it (anything but a certainly-failed one). Must be atomic."""
        ...

    def update(self, reference: str, **changes: object) -> CreationAttempt: ...

    def get(self, reference: str) -> CreationAttempt | None: ...

    def uncertain(self) -> list[CreationAttempt]: ...


class InMemoryLedger:
    """A creation ledger for one process. It prevents duplicates within the running app."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_version: dict[tuple[str, int], CreationAttempt] = {}
        self._by_reference: dict[str, tuple[str, int]] = {}

    def claim(self, attempt: CreationAttempt) -> CreationAttempt | None:
        slot = (attempt.draft_id, attempt.version)
        now = datetime.now(UTC)
        with self._lock:
            # Any live or finished attempt for this draft blocks it, whatever the version, so
            # a draft can never be confirmed into a second Ticket.
            for existing in self._by_version.values():
                if existing.draft_id == attempt.draft_id and existing.state not in RETRYABLE:
                    return existing
            self._by_version[slot] = replace(attempt, created_at=now, updated_at=now)
            self._by_reference[attempt.reference] = slot
            return None

    def update(self, reference: str, **changes: object) -> CreationAttempt:
        with self._lock:
            slot = self._by_reference[reference]
            updated = replace(
                self._by_version[slot],
                updated_at=datetime.now(UTC),
                **changes,  # type: ignore[arg-type]
            )
            self._by_version[slot] = updated
            return updated

    def attempts(self) -> list[CreationAttempt]:
        with self._lock:
            return list(self._by_version.values())

    def get(self, reference: str) -> CreationAttempt | None:
        with self._lock:
            slot = self._by_reference.get(reference)
            return self._by_version.get(slot) if slot else None

    def uncertain(self) -> list[CreationAttempt]:
        return [a for a in self.attempts() if a.state == "uncertain"]


GateOutcome = Literal["created", "already_created", "in_progress", "uncertain", "failed"]


@dataclass(frozen=True)
class GateResult:
    outcome: GateOutcome
    reference: str
    key: str | None = None
    url: str | None = None
    error_kind: TicketingErrorKind | None = None
    retry_after: float | None = None


class ConfirmationGate:
    def __init__(
        self,
        ticketing: Ticketing,
        ledger: CreationLedger,
        reference_factory: Callable[[], str] = new_reference,
        *,
        recheck_lookups: int = 3,
        recheck_wait_seconds: float = 2.0,
    ) -> None:
        self._ticketing = ticketing
        self._ledger = ledger
        self._new_reference = reference_factory
        self._recheck = (recheck_lookups, recheck_wait_seconds)

    def confirm(self, draft: TicketDraft) -> GateResult:
        """Create the Ticket for this exact draft version, at most once. Every claimed attempt
        ends as created, failed (certainly nothing created) or uncertain, never stuck."""
        reference = self._new_reference()
        ticket = _new_ticket(draft, reference)  # built before anything is recorded or sent
        attempt = CreationAttempt(
            reference=reference,
            draft_id=draft.draft_id,
            version=draft.version,
            content_hash=content_hash(draft),
            state="recorded",
        )
        blocking = self._ledger.claim(attempt)
        if blocking is not None:
            return _existing(blocking)

        try:
            self._ledger.update(reference, state="dispatched")
        except Exception:  # nothing was sent: free the version for another confirmation
            self._record(reference, state="failed", error_kind="unavailable")
            return GateResult("failed", reference, error_kind="unavailable")
        try:
            with tracing.span("ticketing.create_ticket", "tool") as span:
                created = self._ticketing.create_ticket(ticket)
                span.set(status="created")
        except TicketingError as exc:
            if exc.kind == "uncertain":
                return self._reconcile_once(reference)
            self._record(reference, state="failed", error_kind=exc.kind)
            return GateResult("failed", reference, error_kind=exc.kind, retry_after=exc.retry_after)
        except Exception:  # anything unexpected after sending: the outcome is unknown
            return self._reconcile_once(reference)
        self._record(reference, state="created", key=created.key, url=created.url)
        return GateResult("created", reference, key=created.key, url=created.url)

    def reconcile(
        self, reference: str, *, lookups: int | None = None, wait_seconds: float | None = None
    ) -> GateResult:
        """Look again for an uncertain attempt's Ticket by SmartDesk Reference, a few times
        with a pause, because Jira's search can lag behind creation (ticket 08). Not finding
        it keeps the attempt uncertain: it is never resubmitted."""
        attempt = self._ledger.get(reference)
        if attempt is None:
            return GateResult("uncertain", reference, error_kind="uncertain")
        if attempt.state == "created":
            return GateResult("already_created", reference, attempt.key, attempt.url)
        if attempt.state != "uncertain":
            return _existing(attempt)
        lookups = self._recheck[0] if lookups is None else lookups
        wait_seconds = self._recheck[1] if wait_seconds is None else wait_seconds
        for lookup in range(lookups):
            if lookup:
                time.sleep(wait_seconds)
            try:
                found = self._ticketing.find_by_reference(reference)
            except Exception:
                found = None
            if found is not None:
                self._record(reference, state="created", key=found.key, url=found.url)
                return GateResult("created", reference, key=found.key, url=found.url)
        return GateResult("uncertain", reference, error_kind="uncertain")

    def reconcile_all(self, *, limit: int = 10) -> int:
        """One lookup for each of the most recent uncertain attempts (at startup), stopping at
        the first lookup failure so startup isn't held up; returns how many resolved."""
        resolved = 0
        for attempt in self._ledger.uncertain()[-limit:]:
            try:
                found = self._ticketing.find_by_reference(attempt.reference)
            except Exception:
                break  # the ticketing system is unreachable: try again next time
            if found is not None:
                self._record(attempt.reference, state="created", key=found.key, url=found.url)
                resolved += 1
        return resolved

    def _record(self, reference: str, **changes: object) -> None:
        """Write an outcome to the ledger after dispatch. A write that keeps failing never
        hides the outcome from the Employee: the row stays in flight, becomes uncertain at
        the next restart and is reconciled by reference (it is never resubmitted)."""
        for attempt in range(3):
            try:
                self._ledger.update(reference, **changes)
                return
            except Exception:
                if attempt == 2:
                    log_event("ledger_write_failed", component="ledger", error_type="write")
                    return
                time.sleep(0.2)

    def _reconcile_once(self, reference: str) -> GateResult:
        """One immediate lookup by reference. Not finding the Ticket proves nothing (search
        can lag), so the attempt then stays uncertain and locked (ADR-0004)."""
        try:
            found = self._ticketing.find_by_reference(reference)
        except Exception:  # any lookup failure leaves the outcome unknown, never stuck
            found = None
        if found is not None:
            self._record(reference, state="created", key=found.key, url=found.url)
            return GateResult("created", reference, key=found.key, url=found.url)
        self._record(reference, state="uncertain", error_kind="uncertain")
        return GateResult("uncertain", reference, error_kind="uncertain")


def _existing(attempt: CreationAttempt) -> GateResult:
    match attempt.state:
        case "created":
            return GateResult("already_created", attempt.reference, attempt.key, attempt.url)
        case "uncertain":
            return GateResult("uncertain", attempt.reference, error_kind="uncertain")
        case _:  # recorded or dispatched: another confirmation is being handled right now
            return GateResult("in_progress", attempt.reference)


def _new_ticket(draft: TicketDraft, reference: str) -> NewTicket:
    return NewTicket(
        email=draft.email,
        summary=draft.title,
        description=f"{draft.description}\n\n{DESCRIPTION_FOOTER}",
        category=draft.category,
        priority=draft.priority,
        reference=reference,
    )
