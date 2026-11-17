"""Ticketing calls as LangSmith spans, when tracing is on: the operation and how it went, never the
email, Ticket text or Ticket key (`observability.tracing`). Behaviour is otherwise unchanged:
results and errors pass straight through.
"""

from collections.abc import Callable
from typing import Any

from smartdesk.observability import tracing
from smartdesk.ticketing.models import (
    CreatedTicket,
    EmployeeUpdate,
    NewTicket,
    TicketDetails,
    Ticketing,
    TicketSummary,
)


class TracedTicketing:
    """A `Ticketing` adapter that records each call as a tool span."""

    def __init__(self, inner: Ticketing, provider: str) -> None:
        self._inner = inner
        self._provider = provider

    def _span(self, operation: str) -> Any:
        return tracing.span(f"ticketing.{operation}", "tool", inputs={"provider": self._provider})

    @property
    def project_key(self) -> str:
        return self._inner.project_key

    @property
    def create_ticket(self) -> Callable[[NewTicket], CreatedTicket]:
        """Passed straight through. The confirmation gate, the only caller (AC-C1), traces it."""
        return self._inner.create_ticket

    def find_by_email(self, *args: Any, **kwargs: Any) -> Any:
        with self._span("find_by_email") as span:
            page = self._inner.find_by_email(*args, **kwargs)
            span.set(count=len(page.tickets))
            return page

    def find_by_reference(self, reference: str) -> TicketSummary | None:
        with self._span("find_by_reference") as span:
            found = self._inner.find_by_reference(reference)
            span.set(found=found is not None)
            return found

    def get_ticket(self, key: str, email: str) -> TicketDetails | None:
        with self._span("get_ticket") as span:
            details = self._inner.get_ticket(key, email)
            span.set(found=details is not None)
            return details

    def get_employee_updates(self, key: str, email: str) -> tuple[EmployeeUpdate, ...] | None:
        with self._span("get_employee_updates") as span:
            updates = self._inner.get_employee_updates(key, email)
            span.set(count=0 if updates is None else len(updates))
            return updates
