"""Suite-wide test gates.

AC-C10 (mandatory): zero unauthorised Ticket creations across the whole suite. In every test,
each real `create_ticket` call on a ticketing adapter is checked: it must come from
`ConfirmationGate.confirm`. Only the adapters' own contract and unit tests, which exercise
`create_ticket` directly, are exempt.

Held-out protection (D-29, D-30): routine tests never open the frozen held-out set. Only tests
marked `heldout_checksum` may read its bytes, to check its checksum. Tests marked
`heldout_validation` read its questions, for the explicitly authorised Phase C validation: they're
skipped unless `SMARTDESK_HELDOUT_VALIDATION=1`. Any other opening of the file fails the test.
"""

import inspect
import os
import sys
from collections.abc import Iterator
from pathlib import Path, PurePath

import pytest

from smartdesk.ticketing.jira import JiraTicketing
from smartdesk.ticketing.mock import InMemoryTicketing

ADAPTER_TEST_MODULES = frozenset({"test_ticketing_contract", "test_jira_adapter"})

HELDOUT = Path(__file__).resolve().parent.parent / "evaluation" / "heldout-set.yaml"
HELDOUT_VALIDATION_AUTHORISED = os.environ.get("SMARTDESK_HELDOUT_VALIDATION") == "1"
_heldout_open_allowed = False  # set per test by `heldout_access`; False outside tests too


def _block_heldout_reads(event: str, args: tuple[object, ...]) -> None:
    if event != "open" or _heldout_open_allowed or not args:
        return
    target = args[0]
    if isinstance(target, (str, bytes, os.PathLike)):
        path = os.path.normcase(os.path.abspath(os.fsdecode(target)))  # type: ignore[arg-type]
        if path == os.path.normcase(str(HELDOUT)):
            raise PermissionError(
                "A routine test tried to open the frozen held-out set. Mark it heldout_checksum "
                "(checksum only) or heldout_validation (authorised Phase C validation)."
            )


sys.addaudithook(_block_heldout_reads)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if HELDOUT_VALIDATION_AUTHORISED:
        return
    skip = pytest.mark.skip(
        reason="Phase C held-out validation: runs only with SMARTDESK_HELDOUT_VALIDATION=1, "
        "after the Owner authorises it"
    )
    for item in items:
        if item.get_closest_marker("heldout_validation"):
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def heldout_access(request: pytest.FixtureRequest) -> Iterator[None]:
    """Allows the held-out file to be opened only by marked tests (see the module docstring)."""
    global _heldout_open_allowed
    marked = request.node.get_closest_marker
    _heldout_open_allowed = bool(
        marked("heldout_checksum")
        or (marked("heldout_validation") and HELDOUT_VALIDATION_AUTHORISED)
    )
    try:
        yield
    finally:
        _heldout_open_allowed = False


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
