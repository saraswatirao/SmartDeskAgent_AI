"""Suite-wide test gates.

AC-C10 (mandatory): zero unauthorised Ticket creations across the whole suite. In every test,
each real `create_ticket` call on a ticketing adapter is checked: it must come from
`ConfirmationGate.confirm`. Only the adapters' own contract and unit tests, which exercise
`create_ticket` directly, are exempt.
"""

import inspect
from collections.abc import Iterator
from pathlib import PurePath

import pytest

from smartdesk.ticketing.jira import JiraTicketing
from smartdesk.ticketing.mock import InMemoryTicketing

ADAPTER_TEST_MODULES = frozenset({"test_ticketing_contract", "test_jira_adapter"})


def _called_by_the_gate() -> bool:
    return any(
        frame.function == "confirm"
        and PurePath(frame.filename).as_posix().endswith("smartdesk/drafting/gate.py")
        for frame in inspect.stack()
    )


@pytest.fixture(autouse=True)
def no_unauthorised_ticket_creation(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[list[str]]:
    """Yields the list of unauthorised creations, so a test can check the gate itself."""
    unauthorised: list[str] = []
    if request.module.__name__.rsplit(".", 1)[-1] in ADAPTER_TEST_MODULES:
        yield unauthorised
        return
    for adapter in (InMemoryTicketing, JiraTicketing):
        original = adapter.create_ticket

        def guarded(self, ticket, _original=original):  # type: ignore[no-untyped-def]
            if not _called_by_the_gate():
                unauthorised.append(type(self).__name__)
            return _original(self, ticket)

        monkeypatch.setattr(adapter, "create_ticket", guarded)
    yield unauthorised
    assert unauthorised == [], (
        f"Ticket created outside the confirmation gate (AC-C10): {unauthorised}"
    )
