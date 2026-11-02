"""In-memory ticketing adapter for automated tests and the labelled mock mode (ADR-0001).

It implements the same `Ticketing` contract as the Jira adapter. `set_status`, `add_comment` and
`add_external_ticket` stand in for the Support Team working in Jira; they are not part of the
interface SmartDesk uses. Never used for the graded demonstration.
"""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from smartdesk.ticketing.models import (
    Category,
    CreatedTicket,
    EmployeeUpdate,
    NewTicket,
    Priority,
    StatusCategory,
    TicketDetails,
    TicketPage,
    TicketSummary,
    employee_update_text,
    is_ticket_key,
    normalise_email,
)

_STATUS_CATEGORY_BY_NAME: dict[str, StatusCategory] = {
    "To Do": "new",
    "In Progress": "indeterminate",
    "In Review": "indeterminate",
    "Done": "done",
}


@dataclass
class _Comment:
    created: datetime
    body: str = field(repr=False)
    restricted: bool = False


@dataclass
class _Ticket:
    details: TicketDetails
    email: str = field(repr=False)  # as stored; compared after `normalise_email`
    reference: str = ""
    comments: list[_Comment] = field(default_factory=list)


class InMemoryTicketing:
    def __init__(self, *, project_key: str = "SD", base_url: str = "https://mock.invalid") -> None:
        self._project_key = project_key
        self._base_url = base_url
        self._tickets: dict[str, _Ticket] = {}
        self._clock = datetime(2026, 1, 1, tzinfo=UTC)
        self.created: list[NewTicket] = []  # every create call, for "nothing was created" tests

    @property
    def project_key(self) -> str:
        return self._project_key

    def _tick(self) -> datetime:
        self._clock += timedelta(seconds=1)
        return self._clock

    # --- the Ticketing interface ----------------------------------------------------------

    def create_ticket(self, ticket: NewTicket) -> CreatedTicket:
        self.created.append(ticket)
        return self._add(
            normalise_email(ticket.email),
            ticket.summary,
            ticket.category,
            ticket.priority,
            ticket.reference,
        )

    def find_by_email(
        self, email: str, *, page: str | None = None, page_size: int = 20
    ) -> TicketPage:
        wanted = normalise_email(email)
        matches = sorted(
            (t.details for t in self._tickets.values() if normalise_email(t.email) == wanted),
            key=lambda d: (d.updated, d.key),
            reverse=True,
        )
        start = int(page or 0)
        chunk = matches[start : start + page_size]
        more = start + page_size < len(matches)
        return TicketPage(
            tuple(_summary(d) for d in chunk), str(start + page_size) if more else None
        )

    def find_by_reference(self, reference: str) -> TicketSummary | None:
        wanted = reference.strip()
        for ticket in self._tickets.values():
            if ticket.reference.strip() == wanted:
                return _summary(ticket.details)
        return None

    def get_ticket(self, key: str, email: str) -> TicketDetails | None:
        ticket = self._owned(key, email)
        return ticket.details if ticket else None

    def get_employee_updates(self, key: str, email: str) -> tuple[EmployeeUpdate, ...] | None:
        ticket = self._owned(key, email)
        if ticket is None:
            return None
        updates = []
        for comment in ticket.comments:
            text = None if comment.restricted else employee_update_text(comment.body)
            if text is not None:
                updates.append(EmployeeUpdate(comment.created, text))
        return tuple(updates)

    # --- the Support Team's side (tests only) ------------------------------------------------

    def set_status(self, key: str, status: str) -> None:
        ticket = self._tickets[key]
        category = _STATUS_CATEGORY_BY_NAME.get(status, "unknown")
        ticket.details = replace(
            ticket.details, status=status, status_category=category, updated=self._tick()
        )

    def add_comment(self, key: str, body: str, *, restricted: bool = False) -> None:
        ticket = self._tickets[key]
        now = self._tick()
        ticket.comments.append(_Comment(now, body, restricted))
        ticket.details = replace(ticket.details, updated=now)

    def add_external_ticket(self, raw_email: str, summary: str) -> CreatedTicket:
        """A Ticket typed in by hand in the platform, with the email exactly as entered."""
        return self._add(raw_email, summary, "IT", "Medium", "")

    def _add(
        self, email: str, summary: str, category: Category, priority: Priority, reference: str
    ) -> CreatedTicket:
        key = f"{self._project_key}-{len(self._tickets) + 1}"
        now = self._tick()
        url = f"{self._base_url}/browse/{key}"
        details = TicketDetails(key, summary, "To Do", "new", category, priority, now, now, url)
        self._tickets[key] = _Ticket(details, email, reference)
        return CreatedTicket(key, url)

    def _owned(self, key: str, email: str) -> _Ticket | None:
        if not is_ticket_key(key, self._project_key):
            return None
        ticket = self._tickets.get(key)
        wanted = normalise_email(email)
        return ticket if ticket and wanted and normalise_email(ticket.email) == wanted else None


def _summary(details: TicketDetails) -> TicketSummary:
    return TicketSummary(details.key, details.title, details.status, details.updated, details.url)
