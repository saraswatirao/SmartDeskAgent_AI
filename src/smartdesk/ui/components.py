"""HTML pieces of the SmartDesk UI (ticket 35), as pure functions.

Every value that comes from a person, the model or Jira is passed through `html.escape`, so it
shows as text and can never inject markup, links or images (AC-J4). The markup uses only the
`sd-*` classes defined in `ui/smartdesk.css`, never Streamlit's internal class names. These
functions have no Streamlit dependency, so they are unit-tested directly.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from html import escape

from smartdesk.drafting.models import TicketDraft, TicketResult
from smartdesk.ticketing.models import EmployeeUpdate, TicketDetails, TicketSummary

HELP_AREAS = ("IT support", "HR policies", "Onboarding", "Payroll & compensation")


@dataclass(frozen=True)
class CategoryCard:
    title: str
    hint: str
    icon: str  # the CSS icon class suffix, such as "it" for `sd-icon-it`
    questions: tuple[str, ...]


# The approved design's welcome cards and starter questions (Owner's edits included).
CATEGORIES: tuple[CategoryCard, ...] = (
    CategoryCard(
        "IT support",
        "Passwords, VPN, devices, access",
        "it",
        ("My account is locked. How do I unlock it?", "How do I connect to the VPN?"),
    ),
    CategoryCard(
        "HR policies",
        "Leave, hybrid working, policies",
        "hr",
        ("How do I request time off?", "What's the work-from-home policy?"),
    ),
    CategoryCard(
        "Onboarding",
        "First days, equipment, accounts",
        "onboarding",
        ("What should I complete in my first week?", "When do I get my laptop?"),
    ),
    CategoryCard(
        "Payroll & compensation",
        "Payday, payslips, reimbursements",
        "payroll",
        ("How do I submit an expense claim?", "Where can I download my payslip or tax form?"),
    ),
)

_BREADCRUMB = chr(0x203A)  # the right-pointing angle quote shown between title and section

# Status labels: each is text plus colour, so colour is never the only signal.
_PILLS: dict[str, str] = {
    "to do": "sd-pill-todo",
    "in progress": "sd-pill-progress",
    "in review": "sd-pill-review",
    "done": "sd-pill-done",
}
_PILLS_BY_CATEGORY: dict[str, str] = {
    "new": "sd-pill-todo",
    "indeterminate": "sd-pill-progress",
    "done": "sd-pill-done",
}


def icon(name: str) -> str:
    """A decorative line icon drawn by CSS (`sd-icon-<name>` in smartdesk.css)."""
    return f'<span class="sd-icon sd-icon-{escape(name)}" aria-hidden="true"></span>'


def _date(value: datetime) -> str:
    return f"{value.day} {value:%b %Y}"


def _time(value: datetime) -> str:
    return f"{value.astimezone():%H:%M}"


def _timestamp(value: datetime) -> str:
    local = value.astimezone()
    zone = local.tzname() or ""
    if " " in zone:
        zone = "".join(word[0] for word in zone.split()).upper()
    return f"{_date(local)}, {local:%I:%M %p} {zone}".strip()


def brand() -> str:
    return (
        '<div class="sd-brand"><div class="sd-brand-mark">'
        + icon("headset")
        + '</div><div class="sd-brand-text"><span class="sd-brand-name">SmartDesk</span>'
        '<span class="sd-brand-sub">NovaTech help desk</span></div></div>'
    )


def help_areas() -> str:
    items = "".join(f'<li class="sd-area">{escape(area)}</li>' for area in HELP_AREAS)
    return f'<h2 class="sd-label">I can help with</h2><ul class="sd-areas">{items}</ul>'


def privacy_note() -> str:
    return (
        '<div class="sd-note">'
        + icon("lock")
        + "<span>I can't see personal records or make changes on company systems.</span></div>"
    )


def email_block(email: str | None) -> str:
    value = escape(email) if email else "Not given yet"
    return f'<h2 class="sd-label">Your email</h2><p class="sd-email" title="{value}">{value}</p>'


_BADGES = {  # mode: (class, short label, full wording)
    "jira": ("sd-badge-live", "Live Jira", "Live Jira · confirmed drafts create real tickets"),
    "mock": ("sd-badge-mock", "Mock mode", "Mock mode · no real tickets are created"),
    "none": ("sd-badge-off", "Tickets off", "Ticket creation isn't configured"),
}


def header(mode: str, *, compact: bool = False) -> str:
    """The top bar, with a ticketing badge for mock or unconfigured modes."""
    if mode == "jira":
        return '<header class="sd-header"><span class="sd-header-title">Help desk</span></header>'
    css, short, full = _BADGES.get(mode, _BADGES["none"])
    label = short if compact else full
    return (
        '<header class="sd-header"><span class="sd-header-title">Help desk</span>'
        f'<span class="sd-badge {css}" title="{escape(full)}" aria-label="{escape(full)}">'
        f'<span class="sd-dot" aria-hidden="true"></span>{escape(label)}</span></header>'
    )


def welcome_hero() -> str:
    return (
        '<div class="sd-hero"><h1>Hi, how can I help today?</h1>'
        "<p>Instant answers to your IT and HR questions, straight from official company guides. "
        "Still stuck? Raise a ticket in seconds.</p></div>"
    )


def category_heading(category: CategoryCard) -> str:
    return (
        f'<div class="sd-cat-head"><span class="sd-cat-icon">{icon(category.icon)}</span>'
        f"<div><h2>{escape(category.title)}</h2>"
        f"<span>{escape(category.hint)}</span></div></div>"
    )


def discover_page() -> str:
    return '<div class="sd-hero"><h1>Discover SmartDesk</h1><p>Content coming soon.</p></div>'


def nav_current(label: str, *, icon_name: str = "chat") -> str:
    return (
        '<nav aria-label="Main"><div class="sd-nav-current" aria-current="page">'
        f"{icon(icon_name)}{escape(label)}</div></nav>"
    )


def workspace_heading() -> str:
    return '<h2 class="sd-label">Your workspace</h2>'


def offer_text(sentence: str) -> str:
    return f'<p class="sd-offer-text">{escape(sentence)}</p>'


def source(document_id: str, title: str, section: str) -> str:
    """One Citation: document ID, title and section."""
    where = f"{title} {_BREADCRUMB} {section}" if section else title
    return f'<div class="sd-source"><b>{escape(document_id)}</b><span>{escape(where)}</span></div>'


def sources(citations: list[tuple[str, str, str]]) -> str:
    """The open "Sources (n)" disclosure under an answer: (document ID, title, section) each."""
    rows = "".join(source(*citation) for citation in citations)
    return (
        f'<details class="sd-sources" open><summary>Sources ({len(citations)})</summary>'
        f"{rows}</details>"
    )


def progress_steps(stages: list[str]) -> str:
    """Live progress: the steps reported so far, the last one in progress. Only steps that
    have actually started are shown; nothing is predicted (no fake progress)."""
    shown = stages or ["Working on it"]
    rows = "".join(
        f'<li class="sd-step sd-step-{"active" if i == len(shown) - 1 else "done"}">'
        f'<span class="sd-step-ring" aria-hidden="true"></span>{escape(stage)}</li>'
        for i, stage in enumerate(shown)
    )
    return (
        '<div class="sd-progress-row" role="status" aria-label="SmartDesk is working">'
        '<span class="sd-avatar" aria-hidden="true"></span>'
        f'<ol class="sd-progress">{rows}</ol></div>'
    )


def tickets_strip() -> str:
    return (
        '<div class="sd-strip-text"><strong>Waiting on a ticket?</strong>'
        "<span>See its status and the Support Team's latest updates.</span></div>"
    )


def empty_workspace() -> str:
    return (
        f'<div class="sd-empty">{icon("doc")}<strong>No ticket draft yet</strong>'
        "<span>When you ask for a ticket, your draft appears here for review. Nothing is sent "
        "until you confirm it.</span></div>"
    )


def draft_card(draft: TicketDraft) -> str:
    """The draft card's head and body (design: Draft.dc.html); its buttons follow below it."""
    category = f"Category · {draft.category}" + (
        " (please check)" if draft.category_uncertain else ""
    )
    priority_css = "sd-tag-high" if draft.priority in ("High", "Critical") else "sd-tag"
    return (
        '<div class="sd-draft-head"><span>Ticket draft</span>'
        f'<span class="sd-version">Version {draft.version}</span></div>'
        '<div class="sd-draft-body">'
        f'<h3 class="sd-draft-title">{escape(draft.title)}</h3>'
        f'<div class="sd-tags"><span class="sd-tag">{escape(category)}</span>'
        f'<span class="{priority_css}">Priority · {escape(draft.priority)}</span></div>'
        f'<div class="sd-field"><span>Email</span><p>{escape(draft.email)}</p></div>'
        f'<div class="sd-field"><span>Description</span><p>{escape(draft.description)}</p></div>'
        f'<p class="sd-unsent">{icon("info")}Nothing has been sent yet.</p></div>'
    )


DRAFT_POINTER = "It's in your workspace. If it looks right, confirm it to create the ticket."
_DRAFT_START = "\n\n**Title:** "


def split_draft_reply(text: str, outro: str) -> tuple[str, str] | None:
    """A reply that displays a draft ("lead, the draft, outro") as (lead, the draft as text).

    The workspace card shows the current draft, so the chat shows only the lead (design);
    None for any other reply. Presentation only: the reply itself is never changed."""
    if not text.endswith(outro) or _DRAFT_START not in text:
        return None
    lead, _, rest = text.partition(_DRAFT_START)
    return lead, (_DRAFT_START.lstrip() + rest[: -len(outro)]).rstrip()


def edit_subtitle(next_version: int) -> str:
    return (
        f'<p class="sd-dialog-sub">Saving makes version {next_version}. '
        "You'll confirm it before anything is sent.</p>"
    )


def result_card(result: TicketResult) -> str:
    if result.status == "created" and result.key:
        return (
            f'<p class="sd-result-title">{icon("check")}Ticket {escape(result.key)} created</p>'
            f'<p class="sd-result-ref">SmartDesk Reference {escape(result.reference)}</p>'
        )
    return (
        f'<p class="sd-result-title">{icon("warning")}Ticket not confirmed</p>'
        '<p class="sd-result-text">SmartDesk sent it but couldn\'t confirm it was created. '
        "Please don't submit it again.</p>"
        f'<p class="sd-result-ref">SmartDesk Reference {escape(result.reference)}</p>'
    )


def pill(status: str, category: str = "") -> str:
    css = _PILLS.get(status.strip().lower()) or _PILLS_BY_CATEGORY.get(category, "sd-pill-todo")
    return f'<span class="sd-pill {css}">{escape(status)}</span>'


def checked_at(when: datetime | None, *, in_jira: bool) -> str:
    """When the list was read; it names Jira only when it really came from Jira."""
    where = "Checked in Jira" if in_jira else "Checked"
    stamp = f"{where} at {_time(when)}" if when else ""
    return (
        '<div class="sd-section-head"><h2 class="sd-label">Your tickets</h2>'
        f'<span class="sd-muted">{escape(stamp)}</span></div>'
    )


def ticket_row(ticket: TicketSummary) -> str:
    return (
        f'<p class="sd-row-title"><span class="sd-key">{escape(ticket.key)}</span> · '
        f"{escape(ticket.title)}</p>"
        f'<p class="sd-row-meta">{pill(ticket.status)}'
        f"<span>updated {_date(ticket.updated)}</span></p>"
    )


def ticket_details(
    details: TicketDetails,
    explanation: str,
    updates: tuple[EmployeeUpdate, ...] | None,
    link_label: str = "",
    *,
    email: str = "",
) -> str:
    if updates is None:
        timeline = (
            "<p class=\"sd-muted\">The Support Team's updates couldn't be loaded right now.</p>"
        )
    elif not updates:
        timeline = (
            '<h4 class="sd-label">Latest update from the Support Team</h4>'
            '<div class="sd-update-empty">'
            + icon("info")
            + "<p>No updates from the Support Team yet.</p></div>"
        )
    else:
        latest = max(updates, key=lambda update: update.created)
        items = (
            f'<li><span class="sd-muted">{escape(_timestamp(latest.created))}</span>'
            f"<p>{escape(latest.text)}</p></li>"
        )
        timeline = (
            '<h4 class="sd-label">Latest update from the Support Team</h4>'
            f'<ul class="sd-timeline">{items}</ul>'
        )
    link = ""
    if link_label and details.url.startswith(("https://", "http://")):
        link = (
            f'<a class="sd-link" href="{escape(details.url)}" target="_blank" '
            f'rel="noopener noreferrer">{escape(link_label)}</a>'
        )
    return (
        f'<div class="sd-details-head"><span class="sd-key">{escape(details.key)}</span>'
        f'<h3 class="sd-details-title">{escape(details.title)}</h3></div>'
        f'<div class="sd-status-box">{pill(details.status, details.status_category)}'
        f"<span>{escape(explanation)}</span></div>"
        '<div class="sd-field"><span>Email</span>'
        f"<p>{escape(email or 'Not available')}</p></div>"
        '<div class="sd-ticket-meta">'
        '<div class="sd-field"><span>Category</span>'
        f"<p>{escape(details.category or 'Not available')}</p></div>"
        '<div class="sd-field"><span>Priority</span>'
        f"<p>{escape(details.priority or 'Not available')}</p></div>"
        '<div class="sd-field"><span>Created on</span>'
        f"<p>{escape(_timestamp(details.created))}</p></div>"
        '<div class="sd-field"><span>Updated on</span>'
        f"<p>{escape(_timestamp(details.updated))}</p></div>"
        "</div>"
        f'<div class="sd-updates">{timeline}</div>{link}'
    )


def notice(title: str, text: str, kind: str = "info") -> str:
    """A workspace notice: loading, empty or error (kind: "loading", "info" or "error")."""
    mark = '<span class="sd-spinner" aria-hidden="true"></span>' if kind == "loading" else ""
    role = ' role="status"' if kind == "loading" else (' role="alert"' if kind == "error" else "")
    return (
        f'<div class="sd-notice sd-notice-{escape(kind)}"{role}>{mark}<div>'
        f"<strong>{escape(title)}</strong><span>{escape(text)}</span></div></div>"
    )


TICKETS_POINTER = "They're in your workspace: choose View to see a ticket's details and updates."
DETAILS_POINTER = "The details and the Support Team's updates are in your workspace."
_DETAILS_START = re.compile(r"\*\*[A-Z][A-Z0-9_]*-\d+\*\* · ")


def split_status_reply(text: str, list_intro: str) -> tuple[str, str, str] | None:
    """A reply that lists tickets or shows one ticket's details, as (kind, lead, the text).

    kind is "list" or "details"; the lead is the list's first sentence or the details'
    first line. The workspace shows the current list or details, so the chat shows only the
    lead (design); None for any other reply. Presentation only: the reply is never changed."""
    if text.startswith(list_intro):
        first = text.split("\n", 1)[0].rstrip(":").rstrip(",")
        return "list", f"{first}.", text
    if _DETAILS_START.match(text) and "\n**Status:** " in text:
        first = text.split("\n", 1)[0]
        return "details", first if first.endswith((".", "?", "!")) else f"{first}.", text
    return None


def stale_tickets(when: datetime | None) -> str:
    stamp = f"Last checked at {_time(when)}." if when else "Not checked yet."
    return (
        '<div class="sd-strip-text"><strong>Your tickets</strong>'
        f"<span>{escape(stamp)} Refresh to see their current status.</span></div>"
    )
