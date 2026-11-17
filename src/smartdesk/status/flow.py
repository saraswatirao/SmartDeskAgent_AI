"""The Ticket Status Check (ticket 09, D-07, D-11, D-12, AC-D1 to AC-D7).

An Employee asks about their Tickets. SmartDesk uses the Session email (asking once if it's
missing) and reads their Tickets live through the ticketing interface, which matches the email
exactly and only returns Employee-Visible Updates (ticket 04). Then:

- one Ticket, a named key in this project ("SD-3"), or a topic that matches exactly one title
  among *all* the Employee's Tickets goes straight to its details; anything else gets a short
  list (key, title, status, last update) and the Employee chooses with a clear choice ("2",
  "the second one", "number 3", "the last one", "SD-4", "show more"). Numbers inside ordinary
  sentences ("my 2 laptops") are never taken as a choice, and an uncertain match is never
  picked;
- details show Jira's actual status with a plain-language explanation, the link and the
  Employee-Visible Updates, with the time they were read; if updates can't be loaded, the
  verified status is still shown and the missing updates are disclosed (AC-G9);
- no Tickets: a clear message, with a Ticket offer only when the Employee described a problem;
- nothing is invented or shown stale: a failed lookup is reported honestly, never as "no
  Tickets". Replies are fixed wording plus Ticket data, escaped so Ticket text can't render as
  links or images; no model writes them.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from smartdesk.conversation import Turn
from smartdesk.drafting.emails import emails_in, is_valid_email
from smartdesk.drafting.models import PendingTicket
from smartdesk.markdown import escape
from smartdesk.routing.intents import Intent
from smartdesk.routing.responders import (
    EscalationOffer,
    SessionChanges,
    TurnContext,
    TurnOutcome,
    UnresolvedRequest,
)
from smartdesk.ticketing.models import (
    EmployeeUpdate,
    TicketDetails,
    Ticketing,
    TicketingError,
    TicketSummary,
)

PAGE_SIZE = 5
MAX_TOPIC_PAGES = 4  # a topic match reads at most this many pages before showing the list

ASK_EMAIL = "To look up your tickets, I need your email address. What email did you use?"
SEVERAL_EMAILS = "I found more than one email address. Which one did you use for your tickets?"
INVALID_EMAIL = (
    "That doesn't look like a complete email address. Could you check it and send it again?"
)
NO_TICKETS = (
    "I couldn't find any tickets for {email}. If you have an issue you'd like help with, just "
    "describe it."
)
NO_TICKETS_OFFER = (
    "I couldn't find any tickets for {email}. Would you like me to create a support ticket "
    "about this?"
)
LIST_INTRO = "Here are your tickets for {email}, most recently updated first:"
LIST_OUTRO = 'Reply with a number (for example "2") or a ticket key to see its details.'
MORE_HINT = 'There are more tickets: say "show more" to see them.'
NO_MORE = "That's all your tickets."
NOT_FOUND = "I couldn't find ticket {key} for {email}."
WHICH_ONE = "Which ticket do you mean? Reply with a number from the list or a ticket key."
UNAVAILABLE = (
    "I couldn't reach the ticketing system to check your tickets just now, so I can't show "
    "their status. Please try again in a few minutes."
)
UPDATES_UNAVAILABLE = (
    "I couldn't load the Support Team's updates right now, so this shows the status only."
)
NO_UPDATES = "There are no updates from the Support Team yet."
UNKNOWN_STATUS = "This is the status shown in the ticketing system."

# Plain-language explanations of Jira's statuses (D-07); anything else shows Jira's own name.
EXPLANATIONS: dict[str, str] = {
    "to do": "Your ticket has been received and is waiting for the Support Team to pick it up.",
    "in progress": "The Support Team is working on it.",
    "in review": "A fix or an answer is being checked before the ticket is closed.",
    "done": (
        "The Support Team has marked it as done. If the problem comes back, tell me and I can "
        "help you raise a new ticket."
    ),
}
_BY_CATEGORY: dict[str, str] = {
    "new": EXPLANATIONS["to do"],
    "indeterminate": EXPLANATIONS["in progress"],
    "done": EXPLANATIONS["done"],
}
_ORDINALS = {
    "first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4,
    "fifth": 5, "5th": 5, "sixth": 6, "6th": 6, "seventh": 7, "7th": 7, "eighth": 8, "8th": 8,
    "ninth": 9, "9th": 9, "tenth": 10, "10th": 10, "last": -1,
}  # fmt: skip
_ORDINAL = "|".join(_ORDINALS)
# Clear choices only: the whole reply is a number or ordinal, or "number 3", "#3",
# "the second one", "the last ticket". Numbers in ordinary sentences never match.
_CHOICES = [
    re.compile(r"^\W*(?:the\s+)?#?(\d{1,2})(?:\s+please)?\W*$", re.I),
    re.compile(r"\b(?:number|no\.?|#)\s*(\d{1,2})\b", re.I),
    re.compile(rf"^\W*(?:the\s+)?({_ORDINAL})(?:\s+(?:one|ticket))?(?:\s+please)?\W*$", re.I),
    re.compile(rf"\bthe\s+({_ORDINAL})\s+(?:one|ticket)\b", re.I),
]
_EMAIL = re.compile(r"\S+@\S+")
_MORE = re.compile(r"\b(show|see|list)\s+(me\s+)?more\b|\bmore\s+tickets\b|\bnext\s+page\b", re.I)
# fmt: off
_STOPWORDS = frozenset({
    "ticket", "tickets", "status", "update", "updates", "issue", "issues", "problem", "request",
    "my", "the", "a", "an", "of", "for", "with", "about", "what", "whats", "is", "are", "any",
    "anyone", "did", "does", "look", "looked", "at", "on", "check", "show", "me", "please",
    "there", "has", "have", "been", "how", "raised", "opened", "created", "news", "happening",
})
# fmt: on


@dataclass(frozen=True)
class StatusView:
    """What the Employee was shown: their Ticket list and, optionally, one Ticket's details.
    Tied to the email it was read for, and stamped with when it was read (AC-D7)."""

    email: str = field(repr=False)
    tickets: tuple[TicketSummary, ...] = ()
    next_page: str | None = None  # more results in the ticketing system
    details: TicketDetails | None = None
    updates: tuple[EmployeeUpdate, ...] | None = None  # None: couldn't be loaded
    retrieved_at: datetime | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "tickets", tuple(self.tickets))
        if self.updates is not None:
            object.__setattr__(self, "updates", tuple(self.updates))


def explanation(details: TicketDetails) -> str:
    return EXPLANATIONS.get(details.status.strip().lower()) or _BY_CATEGORY.get(
        details.status_category, UNKNOWN_STATUS
    )


def _date(value: datetime) -> str:
    return f"{value.day} {value:%b %Y}"


def render_list(view: StatusView, start: int = 1) -> str:
    lines = [LIST_INTRO.format(email=escape(view.email)), ""]
    for number, ticket in enumerate(view.tickets, start=start):
        lines.append(
            f"{number}. **{ticket.key}** · {escape(ticket.title)} · {escape(ticket.status)} · "
            f"updated {_date(ticket.updated)}"
        )
    lines += ["", LIST_OUTRO]
    if view.next_page:
        lines.append(MORE_HINT)
    return "\n".join(lines)


def render_details(details: TicketDetails, updates: tuple[EmployeeUpdate, ...] | None) -> str:
    lines = [
        f"**{details.key}** · {escape(details.title)}",
        "",
        f"**Status:** {escape(details.status)}. {explanation(details)}",
        f"**Last updated:** {_date(details.updated)}",
        f"**Link:** {details.url}",
        "",
    ]
    if updates is None:
        lines.append(UPDATES_UNAVAILABLE)
    elif not updates:
        lines.append(NO_UPDATES)
    else:
        lines.append("**Updates from the Support Team:**")
        lines += [f"- {_date(u.created)}: {escape(u.text)}" for u in updates]
    return "\n".join(lines)


class StatusFlow:
    def __init__(self, ticketing: Ticketing | None, project_key: str = "SD") -> None:
        self._ticketing = ticketing
        self._key = re.compile(rf"\b({re.escape(project_key)}-[1-9][0-9]*)\b", re.I)

    def responders(self) -> dict[Intent, Callable[[TurnContext], TurnOutcome]]:
        return {"status_check": self.status_check}

    # --- the Employee asks -------------------------------------------------------------------

    def status_check(self, context: TurnContext) -> TurnOutcome:
        view = context.status_view
        email = context.email or _single_valid_email(context.message)
        if view is not None and email == view.email and view.tickets:
            chosen = self._choose_from_list(context, view)
            if chosen is not None:
                return chosen
        if email is None:
            return _reply(ASK_EMAIL, changes=self._ask(context), action="status_email_requested")
        return self._lookup(
            email,
            context.message,
            context.classification.search_query,
            save_email=context.email is None,  # an email typed in the question is kept
        )

    def answers_pending_question(self, context: TurnContext) -> bool:
        """The direct reply to "what email did you use?" that contains an email."""
        pending = context.pending
        return (
            pending is not None
            and pending.step == "status"
            and len(context.conversation) == pending.asked_at + 2
            and bool(emails_in(context.message))
        )

    def continue_pending(self, context: TurnContext) -> TurnOutcome:
        found = emails_in(context.message)
        if len(found) > 1:
            return _reply(
                SEVERAL_EMAILS, changes=self._ask(context), action="status_email_ambiguous"
            )
        if not is_valid_email(found[0]):
            return _reply(INVALID_EMAIL, changes=self._ask(context), action="status_email_invalid")
        assert context.pending is not None
        question = context.pending.request.question
        return self._lookup(found[0], question, "", save_email=True)

    # --- UI actions --------------------------------------------------------------------------

    def check_my_tickets(self, context: TurnContext) -> TurnOutcome:
        email = context.email
        if email is None:
            return _reply(ASK_EMAIL, changes=self._ask(context), action="status_email_requested")
        return self._lookup(email, "Check my tickets.", "")

    def view_ticket(self, context: TurnContext, key: str) -> TurnOutcome:
        if context.email is None:
            return self.status_check(context)
        return self._details(context.email, key, keep=context.status_view)

    def more_tickets(self, context: TurnContext) -> TurnOutcome:
        view = context.status_view
        if view is None or context.email is None or view.email != context.email:
            return self.status_check(context)
        return self._more(view)

    # --- helpers -------------------------------------------------------------------------------

    def _ask(self, context: TurnContext) -> SessionChanges:
        request = UnresolvedRequest(context.message)
        return SessionChanges(pending=PendingTicket("status", request, len(context.conversation)))

    def _choose_from_list(self, context: TurnContext, view: StatusView) -> TurnOutcome | None:
        message = context.message
        if _MORE.search(message):
            return self._more(view)
        keys = self._keys(message)
        if len(keys) == 1:
            return self._details(view.email, keys[0], keep=view)
        number = _choice(message)
        if number is None:
            return None
        if number == -1:
            number = len(view.tickets)
        if 1 <= number <= len(view.tickets):
            return self._details(view.email, view.tickets[number - 1].key, keep=view)
        return _reply(WHICH_ONE, action="status_choice_unclear")

    def _keys(self, message: str) -> list[str]:
        return list(dict.fromkeys(k.upper() for k in self._key.findall(message)))

    def _lookup(
        self, email: str, message: str, topic: str, *, save_email: bool = False
    ) -> TurnOutcome:
        if self._ticketing is None:
            return _reply(UNAVAILABLE, action="status_unavailable")
        keys = self._keys(message)
        if len(keys) == 1:
            return self._details(email, keys[0], save_email=save_email)
        try:
            page = self._ticketing.find_by_email(email, page_size=PAGE_SIZE)
        except TicketingError:
            return _reply(UNAVAILABLE, action="status_unavailable")
        saved = email if save_email else None
        if not page.tickets:
            return self._none_found(email, message, topic, saved)
        words = _topic_words(topic or message)
        if words:
            matched = self._unique_topic_match(email, page.tickets, page.next_page, words)
            if matched is not None:
                return self._details(email, matched.key, save_email=save_email)
        if len(page.tickets) == 1 and page.next_page is None and message != "Check my tickets.":
            return self._details(email, page.tickets[0].key, save_email=save_email)
        view = StatusView(email, page.tickets, page.next_page, retrieved_at=_now())
        return _reply(
            render_list(view),
            changes=SessionChanges(email=saved, clear_pending=True, status_view=view),
            action="status_list",
        )

    def _unique_topic_match(
        self,
        email: str,
        tickets: tuple[TicketSummary, ...],
        next_page: str | None,
        words: set[str],
    ) -> TicketSummary | None:
        """The one Ticket whose title shares a meaningful word with the topic, checked across
        all the Employee's Tickets (a few pages at most). Two or more matches, or Tickets left
        unchecked, are uncertain: the list is shown instead (AC-D3)."""
        assert self._ticketing is not None
        matches = [t for t in tickets if words & _title_words(t.title)]
        for _ in range(MAX_TOPIC_PAGES - 1):
            if next_page is None or len(matches) > 1:
                break
            try:
                page = self._ticketing.find_by_email(email, page=next_page, page_size=PAGE_SIZE)
            except TicketingError:
                return None
            matches += [t for t in page.tickets if words & _title_words(t.title)]
            next_page = page.next_page
        return matches[0] if len(matches) == 1 and next_page is None else None

    def _none_found(self, email: str, message: str, topic: str, saved: str | None) -> TurnOutcome:
        """No Tickets. A Ticket offer only when the Employee described a problem (AC-D4)."""
        changes = SessionChanges(email=saved, clear_pending=True, clear_status_view=True)
        described = bool(_topic_words(topic or message))
        if not described:
            return _reply(
                NO_TICKETS.format(email=escape(email)), changes=changes, action="status_none"
            )
        request = UnresolvedRequest(message)
        return TurnOutcome(
            Turn(role="assistant", content=NO_TICKETS_OFFER.format(email=escape(email))),
            "status_check",
            request=request,
            escalation_offer=EscalationOffer(request, "ticket_request"),
            changes=changes,
            ticket_action="status_none_offered",
        )

    def _more(self, view: StatusView) -> TurnOutcome:
        if self._ticketing is None or view.next_page is None:
            return _reply(NO_MORE, action="status_no_more")
        try:
            page = self._ticketing.find_by_email(
                view.email, page=view.next_page, page_size=PAGE_SIZE
            )
        except TicketingError:
            return _reply(UNAVAILABLE, action="status_unavailable")
        seen = {t.key for t in view.tickets}
        fresh = tuple(t for t in page.tickets if t.key not in seen)
        updated = StatusView(
            view.email, (*view.tickets, *fresh), page.next_page, retrieved_at=_now()
        )
        shown = StatusView(view.email, fresh, page.next_page)
        text = render_list(shown, start=len(view.tickets) + 1) if fresh else NO_MORE
        return _reply(text, changes=SessionChanges(status_view=updated), action="status_more")

    def _details(
        self,
        email: str,
        key: str,
        *,
        save_email: bool = False,
        keep: StatusView | None = None,
    ) -> TurnOutcome:
        if self._ticketing is None:
            return _reply(UNAVAILABLE, action="status_unavailable")
        saved = email if save_email else None
        try:
            details = self._ticketing.get_ticket(key, email)
        except TicketingError:
            return _reply(UNAVAILABLE, action="status_unavailable")
        if details is None:
            return _reply(
                NOT_FOUND.format(key=key, email=escape(email)),
                changes=SessionChanges(email=saved, clear_pending=True),
                action="status_not_found",
            )
        try:
            updates = self._ticketing.get_employee_updates(key, email)
        except TicketingError:
            updates = None  # the verified status is still shown (AC-G9)
        base = keep if keep is not None and keep.email == email else StatusView(email)
        view = replace(base, details=details, updates=updates, retrieved_at=_now())
        return _reply(
            render_details(details, updates),
            changes=SessionChanges(email=saved, clear_pending=True, status_view=view),
            action="status_details",
        )


def _reply(text: str, *, changes: SessionChanges | None = None, action: str) -> TurnOutcome:
    return TurnOutcome(
        Turn(role="assistant", content=text), "status_check", changes=changes, ticket_action=action
    )


def _now() -> datetime:
    return datetime.now(UTC)


def _single_valid_email(message: str) -> str | None:
    found = emails_in(message)
    return found[0] if len(found) == 1 and is_valid_email(found[0]) else None


def _choice(message: str) -> int | None:
    """A clear choice from a list ("2", "number 2", "the second one", "the last one")."""
    for pattern in _CHOICES:
        match = pattern.search(message.strip())
        if match:
            value = match.group(1).lower()
            return int(value) if value.isdigit() else _ORDINALS[value]
    return None


def _title_words(title: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", title.lower()))


def _topic_words(topic: str) -> set[str]:
    without_emails = _EMAIL.sub(" ", topic)
    return {w for w in re.findall(r"[a-z0-9]{3,}", without_emails.lower()) if w not in _STOPWORDS}
