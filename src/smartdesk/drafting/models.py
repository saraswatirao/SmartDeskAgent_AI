"""Ticket Drafts and the Draft Manager rules (spec module 8, D-04, D-11, D-23, ADR-0002).

Plain code, no model calls:
- at most one active draft per Session, with a stable `draft_id` and a `version`;
- every change (an Employee edit or an email change) makes a new version, so a confirmation
  given for an earlier version is never valid (ticket 07);
- the model never rewrites a draft after it is shown: only changes the Employee asks for are
  applied, and every change is reported back, so nothing is overwritten silently;
- fields the Employee changed are remembered in `edited`.

Nothing here creates a Ticket; that happens only through the confirmation gate (ticket 07).
"""

import uuid
from dataclasses import dataclass, field, replace
from typing import Literal

from smartdesk.routing.responders import UnresolvedRequest
from smartdesk.ticketing.models import Category, Priority

DraftField = Literal["email", "title", "description", "category", "priority"]
FIELD_LABELS: dict[DraftField, str] = {
    "email": "email",
    "title": "title",
    "description": "description",
    "category": "category",
    "priority": "priority",
}
MAX_TITLE_CHARS = 120
MAX_DESCRIPTION_CHARS = 3000


class StaleDraftError(Exception):
    """An action named a draft or version that is no longer the current one."""


@dataclass(frozen=True)
class TicketDraft:
    draft_id: str
    version: int
    email: str = field(repr=False)
    title: str = field(repr=False)
    description: str = field(repr=False)
    category: Category = "IT"
    priority: Priority = "Medium"  # D-13 default; the Employee's edit wins
    category_uncertain: bool = False  # shown as "please check" in the draft (AC-C7)
    edited: tuple[DraftField, ...] = ()  # fields the Employee has changed
    request: UnresolvedRequest | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        # Session checkpoints restore tuples as lists; keep the value immutable and comparable.
        object.__setattr__(self, "edited", tuple(self.edited))


@dataclass(frozen=True)
class PendingTicket:
    """A Ticket the Employee asked for, waiting for their email or a short problem description."""

    step: Literal["email", "detail", "status"]  # status: the email for a Status Check
    request: UnresolvedRequest = field(repr=False)
    asked_at: int = 0  # conversation length when SmartDesk asked, to recognise the direct reply


@dataclass(frozen=True)
class DraftChanges:
    """Field values the Employee asked to change; None leaves a field as it is."""

    email: str | None = field(default=None, repr=False)
    title: str | None = field(default=None, repr=False)
    description: str | None = field(default=None, repr=False)
    category: Category | None = None
    priority: Priority | None = None


def new_draft(
    *,
    email: str,
    title: str,
    description: str,
    category: Category,
    category_uncertain: bool,
    request: UnresolvedRequest,
) -> TicketDraft:
    return TicketDraft(
        draft_id=uuid.uuid4().hex,
        version=1,
        email=email,
        title=clip(title, MAX_TITLE_CHARS, single_line=True),
        description=clip(description, MAX_DESCRIPTION_CHARS),
        category=category,
        category_uncertain=category_uncertain,
        request=request,
    )


def apply_changes(
    draft: TicketDraft, changes: DraftChanges
) -> tuple[TicketDraft, tuple[DraftField, ...]]:
    """The draft with the Employee's changes as a new version, and the fields that changed.
    Callers check lengths and blanks first (`problems`), so nothing is cut or dropped silently.
    """
    values: dict[DraftField, object] = {}
    if changes.email is not None:
        values["email"] = changes.email
    if changes.title is not None and changes.title.strip():
        values["title"] = clip(changes.title, MAX_TITLE_CHARS, single_line=True)
    if changes.description is not None and changes.description.strip():
        values["description"] = clip(changes.description, MAX_DESCRIPTION_CHARS)
    if changes.category is not None:
        values["category"] = changes.category
    if changes.priority is not None:
        values["priority"] = changes.priority
    changed: tuple[DraftField, ...] = tuple(
        name for name, value in values.items() if getattr(draft, name) != value
    )
    if not changed:
        return draft, ()
    updates: dict[str, object] = {name: values[name] for name in changed}
    if "category" in changed:
        updates["category_uncertain"] = False  # the Employee has chosen
    edited: tuple[DraftField, ...] = tuple(dict.fromkeys((*draft.edited, *changed)))
    return replace(draft, version=draft.version + 1, edited=edited, **updates), changed


def problems(changes: DraftChanges) -> str | None:
    """Why these changes can't be applied as given, or None. Never cut or drop silently."""
    for name, text, limit in (
        ("title", changes.title, MAX_TITLE_CHARS),
        ("description", changes.description, MAX_DESCRIPTION_CHARS),
    ):
        if text is not None and not text.strip():
            return f"A ticket needs a {name}, so I kept the current one."
        if text is not None and len(text.strip()) > limit:
            return f"The {name} can be at most {limit} characters, so I haven't changed it."
    return None


def check_current(draft: TicketDraft | None, draft_id: str, version: int) -> TicketDraft:
    if draft is None or (draft.draft_id, draft.version) != (draft_id, version):
        raise StaleDraftError
    return draft


def clip(text: str, limit: int, *, single_line: bool = False) -> str:
    cleaned = " ".join(text.split()) if single_line else text.strip()
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[: limit - 1].rsplit(" ", 1)[0] if " " in cleaned[:limit] else cleaned[: limit - 1]
    return cut.rstrip() + "…"


ActionKind = Literal[
    "accept_offer",
    "decline_offer",
    "edit_draft",
    "cancel_draft",
    "confirm_draft",
    "check_ticket",
    "check_my_tickets",
    "view_ticket",
    "more_tickets",
]


@dataclass(frozen=True)
class Action:
    """A button or draft-card action from the UI, handled without the Intent Classifier.

    Draft actions name the draft and version the Employee was looking at; an action on an
    outdated draft is refused (D-23)."""

    kind: ActionKind
    draft_id: str = ""
    version: int = 0
    changes: DraftChanges | None = None
    ticket_key: str = ""  # for "view_ticket"


@dataclass(frozen=True)
class TicketResult:
    """The outcome of the latest confirmed draft, for the result card (ticket 07)."""

    status: Literal["created", "uncertain"]
    reference: str  # the SmartDesk Reference
    title: str = field(repr=False)
    key: str | None = None  # only when created: success is never shown without a key
    url: str | None = None
