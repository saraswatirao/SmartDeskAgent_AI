"""The drafting conversation (ticket 06, D-04, D-11, D-23, ADR-0002).

Handles ticket requests (typed, or by accepting an Escalation Offer), the Employee's email,
typed and draft-card edits, and cancelling. Every reply is fixed wording plus the draft's own
fields; the only model calls are the draft proposal and reading a typed edit
(`drafting.generation`). Nothing here can create a Ticket: confirming the current draft version
is the confirmation gate's job (ticket 07).
"""

import re
from collections.abc import Callable
from dataclasses import replace

from smartdesk.conversation import Turn
from smartdesk.drafting.emails import emails_in, is_valid_email
from smartdesk.drafting.gate import ConfirmationGate
from smartdesk.drafting.generation import propose_draft, requested_changes
from smartdesk.drafting.models import (
    FIELD_LABELS,
    Action,
    DraftChanges,
    DraftField,
    PendingTicket,
    StaleDraftError,
    TicketDraft,
    TicketResult,
    apply_changes,
    check_current,
    new_draft,
    problems,
)
from smartdesk.llm.provider import LLMProvider
from smartdesk.markdown import escape
from smartdesk.routing.intents import Intent, IntentResult
from smartdesk.routing.responders import (
    SessionChanges,
    TurnContext,
    TurnOutcome,
    UnresolvedRequest,
    is_bare_confirmation,
    which_topic_question,
)

ASK_EMAIL = (
    "I can create a support ticket for this. What email address should the NovaTech Support "
    "Team use to contact you?"
)
EMAIL_REASON = (
    "The Support Team uses your email to reply to you about the ticket, and I use it to find "
    "your tickets when you ask about their status. What email address should they use?"
)
NO_EMAIL_FOUND = (
    "I couldn't find an email address in your message. Please type the email address the "
    "Support Team should use, for example name@novatech.example."
)
INVALID_EMAIL = (
    "That doesn't look like a complete email address. Could you check it and send it again?"
)
SEVERAL_EMAILS = "I found more than one email address. Which one should the Support Team use?"
ASK_DETAIL = "What problem or request should the ticket be about? A sentence or two is enough."
DRAFT_INTRO = "Here's your ticket draft. Please check it: nothing has been sent yet."
DRAFT_ALREADY = "You already have a ticket draft in progress. Here it is again."
DRAFT_OUTRO = (
    "If it looks right, confirm it to create the ticket. You can also tell me what to change, "
    "edit it on the draft card, or cancel it."
)
CONFIRM_SHOWN_DRAFT = "Before I create the ticket, please check this draft and confirm it."
NO_DRAFT_TO_CONFIRM = "There's no ticket draft to confirm right now."
CREATION_UNAVAILABLE = "Ticket creation isn't available in this setup, so nothing was sent."
CREATED = (
    "Your ticket {key} has been created. You can follow it here: [Jira link]({url})\n\n"
    "SmartDesk Reference: {reference}"
)
ALREADY_CREATED = "That draft was already submitted: your ticket is {key} ([Jira link]({url}))."
IN_PROGRESS = (
    "Your ticket is already being created. Please wait a moment rather than confirming again."
)
UNCERTAIN = (
    "I sent your ticket, but I couldn't confirm that it was created. To avoid a duplicate, "
    "please don't submit it again.\n\nSmartDesk Reference: {reference}\n\nThe Support Team "
    "can find the ticket with this reference, so please quote it if you contact them. You can "
    "also ask me to check again in a few minutes."
)
NOTHING_TO_CHECK = "There's no unconfirmed ticket to check right now."
_CHECK_AGAIN = re.compile(
    r"\bcheck\b.*\bagain\b|\b(was|has|is)\s+(it|my\s+ticket|the\s+ticket)\s+(been\s+)?created\b",
    re.IGNORECASE,
)
FOUND_AFTER_CHECK = (
    "Good news: your ticket {key} was created. You can follow it here: [Jira link]({url})\n\n"
    "SmartDesk Reference: {reference}"
)
STILL_UNCERTAIN = (
    "I still can't confirm that the ticket was created, so please don't submit it again. "
    "The Support Team can find it with SmartDesk Reference {reference}; you can also ask me to "
    "check again in a few minutes."
)
_NOT_CREATED = "so the ticket wasn't created. Your draft is kept"
FAILED: dict[str, str] = {
    "unavailable": (
        f"I couldn't reach the ticketing system, {_NOT_CREATED}: please try confirming again in "
        "a few minutes."
    ),
    "rate_limited": (
        f"The ticketing system is busy, {_NOT_CREATED}: please try again in about {{wait}} seconds."
    ),
    "rejected": (
        f"The ticketing system rejected the ticket, {_NOT_CREATED}; please check it and try "
        "again, or contact the Support Team directly."
    ),
    "authentication": (
        f"SmartDesk can't sign in to the ticketing system right now, {_NOT_CREATED}; please "
        "try again later."
    ),
    "permission": (
        f"SmartDesk isn't allowed to create tickets right now, {_NOT_CREATED}; please try "
        "again later."
    ),
    "misconfigured": (
        f"The ticketing system isn't set up correctly, {_NOT_CREATED}; please try again later."
    ),
}
NO_DRAFT_TO_EDIT = "There's no ticket draft to change right now."
NO_DRAFT_TO_CANCEL = "There's no ticket draft to cancel right now."
EDIT_UNCLEAR = (
    'I\'m not sure what to change. You can say, for example, "set the priority to High" or '
    '"add that it started on Monday", or use Edit on the draft card.'
)
NOTHING_CHANGED = "That's what the draft already says, so I haven't changed anything."
DRAFT_CANCELLED = "I've cancelled the ticket draft. Nothing was sent to the Support Team."
REQUEST_CANCELLED = "Okay, I won't create a ticket."
OFFER_DECLINED = "No problem, I won't create a ticket. Is there anything else I can help with?"
NO_OPEN_OFFER = "There's no ticket offer open right now. Just tell me if you'd like a ticket."
STALE_DRAFT = (
    "That draft has changed since you opened it, so I haven't applied that action. Here's the "
    "latest version."
)
EMAIL_SAVED = "Thanks, I'll use {email} for tickets in this conversation."
EMAIL_ON_DRAFT = "I've updated the email on your ticket draft to {email}."


def render_draft(draft: TicketDraft) -> str:
    """The draft as text, for the conversation history and text-only clients. Draft text is
    escaped, so it can't render as links or images."""
    category = draft.category + (
        " (please check: this could be IT or HR)" if draft.category_uncertain else ""
    )
    return (
        f"**Title:** {escape(draft.title)}\n\n"
        f"**Category:** {category}\n\n"
        f"**Priority:** {draft.priority}\n\n"
        f"**Email:** {escape(draft.email)}\n\n"
        f"**Description:**\n\n{escape(draft.description)}"
    )


def _reply(
    context: TurnContext,
    intent: Intent,
    text: str,
    *,
    changes: SessionChanges | None = None,
    action: str | None = None,
    request: UnresolvedRequest | None = None,
) -> TurnOutcome:
    shown = (text.draft.draft_id, text.draft.version) if isinstance(text, _Shown) else None
    return TurnOutcome(
        Turn(role="assistant", content=str(text)),
        intent,
        request=request,
        changes=changes,
        ticket_action=action,
        shown_draft=shown,
    )


class _Shown(str):
    """Reply text that displays a draft, remembering which version (for typed confirmation)."""

    draft: TicketDraft


def _show(draft: TicketDraft, lead: str) -> str:
    text = _Shown(f"{lead}\n\n{render_draft(draft)}\n\n{DRAFT_OUTRO}")
    text.draft = draft
    return text


def _changed_summary(draft: TicketDraft, changed: tuple[DraftField, ...]) -> str:
    parts = []
    for name in changed:
        if name in ("category", "priority", "email"):
            parts.append(f"{FIELD_LABELS[name]} → {getattr(draft, name)}")
        else:
            parts.append(FIELD_LABELS[name])
    return "I've updated the " + ", ".join(parts) + "."


class DraftingFlow:
    def __init__(self, llm: LLMProvider, gate: ConfirmationGate | None = None) -> None:
        self._llm = llm
        self._gate = gate  # None when no ticketing is configured: nothing can be created

    # --- intents ------------------------------------------------------------------------------

    def responders(self) -> dict[Intent, Callable[[TurnContext], TurnOutcome]]:
        return {
            "ticket_request": self.ticket_request,
            "email_provided": self.email_provided,
            "draft_edit": self.typed_edit,
            "draft_cancel": self.cancel,
            "draft_confirm": self.typed_confirm,
        }

    def typed_confirm(self, context: TurnContext) -> TurnOutcome:
        """A typed "yes, submit it" confirms only the draft version SmartDesk just displayed;
        after anything else (an interruption, an edit elsewhere) the draft is shown again and
        must be confirmed afresh (AC-C1, AC-F2)."""
        draft = context.draft
        if draft is None:
            return _reply(context, "draft_confirm", NO_DRAFT_TO_CONFIRM)
        if context.shown_draft != (draft.draft_id, draft.version):
            return _reply(
                context,
                "draft_confirm",
                _show(draft, CONFIRM_SHOWN_DRAFT),
                action="confirmation_reshown",
            )
        return self._confirm(context, draft)

    def ticket_request(self, context: TurnContext) -> TurnOutcome:
        """Start a draft for the right request; ask when it's unclear which (ticket 17)."""
        if context.draft is not None:  # one active draft per Session (D-11, AC-F3)
            return _reply(
                context,
                "ticket_request",
                _show(context.draft, DRAFT_ALREADY),
                action="draft_reshown",
            )
        waiting_for_email = context.pending is not None and context.pending.step == "email"
        if waiting_for_email and context.classification.ticket_topic != "new_problem":
            # Still about the same request (such as "why do you need my email?"): keep it.
            return self._ask_again(context, EMAIL_REASON, "email_requested_again")
        if context.pending is not None and context.pending.step in ("detail", "category"):
            # The reply to "what should the ticket be about?", recognised by the classifier.
            request = (
                context.pending.request.with_follow_up(context.message)
                if context.pending.step == "category"
                else UnresolvedRequest(context.message)
            )
            return self._begin(context, request, has_context=True)
        previous, topic = context.previous_request, context.classification.ticket_topic
        if context.open_offer is not None and is_bare_confirmation(context.message):
            previous, topic = context.open_offer.request, "previous_topic"  # accepting the offer
        if previous is not None and topic == "unclear":
            return TurnOutcome(
                Turn(role="assistant", content=which_topic_question(previous)),
                "ticket_request",
                outcome="clarification",
                request=previous,
            )
        if previous is not None and topic == "previous_topic":
            request = previous.with_follow_up(context.message)
        else:
            request = UnresolvedRequest(context.message)
        request = request.with_notes(context.notes)  # e.g. the IT Agent's troubleshooting notes
        return self._begin(
            context, request, has_context=previous is not None and topic == "previous_topic"
        )

    def email_provided(self, context: TurnContext) -> TurnOutcome:
        found = emails_in(context.message)
        if not found:
            return self._ask_again(context, NO_EMAIL_FOUND, "email_missing")
        if len(found) > 1:
            return self._ask_again(context, SEVERAL_EMAILS, "email_ambiguous")
        email = found[0]
        if not is_valid_email(email):
            return self._ask_again(context, INVALID_EMAIL, "email_invalid")
        if context.authenticated_email and email.strip().lower() != context.authenticated_email:
            return _reply(
                context,
                "email_provided",
                "Tickets use your signed-in email. Sign out to use a different account.",
                action="email_change_refused",
            )
        if context.pending is not None and context.pending.step == "email":
            return self._begin(context, context.pending.request, email=email, has_context=True)
        if context.draft is not None:
            draft, changed = apply_changes(context.draft, DraftChanges(email=email))
            if not changed:
                return _reply(context, "email_provided", _show(draft, NOTHING_CHANGED))
            lead = EMAIL_ON_DRAFT.format(email=email)
            return _reply(
                context,
                "email_provided",
                _show(draft, lead),
                changes=SessionChanges(email=email, draft=draft, clear_status_view=True),
                action="draft_email_changed",
            )
        return _reply(
            context,
            "email_provided",
            EMAIL_SAVED.format(email=email),
            changes=SessionChanges(email=email, clear_status_view=True),
            action="email_saved",
        )

    def typed_edit(self, context: TurnContext) -> TurnOutcome:
        if context.draft is None:
            return _reply(context, "draft_edit", NO_DRAFT_TO_EDIT)
        changes = requested_changes(self._llm, context.conversation, context.draft)
        return self._edit(context, context.draft, changes, intent="draft_edit")

    def cancel(self, context: TurnContext) -> TurnOutcome:
        if context.draft is not None:
            return _reply(
                context,
                "draft_cancel",
                DRAFT_CANCELLED,
                changes=SessionChanges(clear_draft=True, clear_pending=True),
                action="draft_cancelled",
            )
        if context.pending is not None:
            return _reply(
                context,
                "draft_cancel",
                REQUEST_CANCELLED,
                changes=SessionChanges(clear_pending=True),
                action="request_cancelled",
            )
        return _reply(context, "draft_cancel", NO_DRAFT_TO_CANCEL)

    # --- a reply to SmartDesk's own question, without the classifier ---------------------------

    def answers_pending_question(self, context: TurnContext) -> bool:
        """Whether this message is the direct reply to SmartDesk's email question and contains
        an email: only then is the classifier skipped. Anything else, and any later message, is
        classified as usual, so an unrelated message is never taken as the answer."""
        pending = context.pending
        return (
            pending is not None
            and pending.step == "email"
            and len(context.conversation) == pending.asked_at + 2
            and bool(emails_in(context.message))
        )

    def continue_pending(self, context: TurnContext) -> TurnOutcome:
        return self.email_provided(context)

    # --- UI actions ----------------------------------------------------------------------------

    def action(self, context: TurnContext, action: Action) -> TurnOutcome:
        match action.kind:
            case "accept_offer":
                offer = context.open_offer
                if offer is None:
                    return _reply(context, "ticket_request", NO_OPEN_OFFER)
                if context.draft is not None:
                    return _reply(
                        context,
                        "ticket_request",
                        _show(context.draft, DRAFT_ALREADY),
                        action="draft_reshown",
                    )
                return self._begin(context, offer.request, has_context=True)
            case "decline_offer":
                if context.open_offer is None:
                    return _reply(context, "small_talk", NO_OPEN_OFFER)
                return _reply(context, "small_talk", OFFER_DECLINED, action="offer_declined")
            case "edit_draft":
                try:
                    draft = check_current(context.draft, action.draft_id, action.version)
                except StaleDraftError:
                    return self._stale(context, "draft_edit")
                return self._edit(
                    context, draft, action.changes or DraftChanges(), intent="draft_edit"
                )
            case "confirm_draft":
                try:
                    draft = check_current(context.draft, action.draft_id, action.version)
                except StaleDraftError:
                    return self._stale(context, "draft_confirm")
                return self._confirm(context, draft)
            case "check_ticket":
                return self._check_again(context)
            case "check_my_tickets" | "view_ticket" | "more_tickets":  # handled by the status flow
                return _reply(context, "status_check", NO_OPEN_OFFER)
            case "cancel_draft":
                try:
                    check_current(context.draft, action.draft_id, action.version)
                except StaleDraftError:
                    return self._stale(context, "draft_cancel")
                return self.cancel(context)

    # --- helpers --------------------------------------------------------------------------------

    def _begin(
        self,
        context: TurnContext,
        request: UnresolvedRequest,
        *,
        email: str | None = None,
        has_context: bool,
    ) -> TurnOutcome:
        """Ask for the email if it's unknown, then draft (asking for a description only when
        there is no problem at all to describe)."""
        email = email or context.email or _single_valid_email(context.message)
        if email is None:
            return _reply(
                context,
                "ticket_request",
                ASK_EMAIL,
                changes=SessionChanges(
                    pending=PendingTicket("email", request, len(context.conversation))
                ),
                action="email_requested",
                request=request,
            )
        proposal = propose_draft(self._llm, context.conversation, request, email)
        if proposal.needs_detail and not has_context:
            return _reply(
                context,
                "ticket_request",
                ASK_DETAIL,
                changes=SessionChanges(
                    email=email,
                    pending=PendingTicket("detail", request, len(context.conversation)),
                ),
                action="detail_requested",
                request=request,
            )
        if proposal.category_uncertain:
            return _reply(
                context,
                "ticket_request",
                "Could you describe the single issue this ticket should cover? "
                "I need to identify whether it belongs to IT support or HR before drafting it.",
                changes=SessionChanges(
                    email=email,
                    pending=PendingTicket("category", request, len(context.conversation)),
                ),
                action="category_clarification_requested",
                request=request,
            )
        draft = new_draft(
            email=email,
            title=proposal.title,
            description=proposal.description,
            category=proposal.category,
            category_uncertain=proposal.category_uncertain,
            request=request,
        )
        return _reply(
            context,
            "ticket_request",
            _show(draft, DRAFT_INTRO),
            changes=SessionChanges(email=email, draft=draft, clear_pending=True),
            action="draft_created",
            request=request,
        )

    def _edit(
        self, context: TurnContext, draft: TicketDraft, changes: DraftChanges, *, intent: Intent
    ) -> TurnOutcome:
        if (
            context.authenticated_email
            and changes.email is not None
            and changes.email.strip().lower() != context.authenticated_email
        ):
            return _reply(
                context,
                intent,
                _show(draft, "Tickets use your signed-in email; the email wasn't changed."),
                action="email_change_refused",
            )
        if changes.email is not None and not is_valid_email(changes.email):
            return _reply(context, intent, _show(draft, INVALID_EMAIL), action="email_invalid")
        problem = problems(changes)
        if problem is not None:
            return _reply(context, intent, _show(draft, problem), action="draft_edit_refused")
        if changes.email is not None:
            changes = replace(changes, email=changes.email.strip().lower())
        updated, changed = apply_changes(draft, changes)
        category_locked = changes.category is not None and changes.category != draft.category
        locked_message = (
            f"The category stays {draft.category}, based on the issue identified for this draft. "
            "To report a different issue, cancel this draft and describe the new issue."
        )
        if not changed:
            unclear = changes == DraftChanges()
            return _reply(
                context,
                intent,
                _show(
                    draft,
                    locked_message
                    if category_locked
                    else EDIT_UNCLEAR
                    if unclear
                    else NOTHING_CHANGED,
                ),
            )
        email_change = changes.email if "email" in changed else None
        return _reply(
            context,
            intent,
            _show(
                updated,
                _changed_summary(updated, changed)
                + (" " + locked_message if category_locked else ""),
            ),
            changes=SessionChanges(
                email=email_change, draft=updated, clear_status_view=email_change is not None
            ),
            action="draft_edited",
        )

    def _ask_again(self, context: TurnContext, text: str, action: str) -> TurnOutcome:
        """Explain an unusable email reply; a pending email question is asked afresh."""
        pending = context.pending
        if pending is None or pending.step != "email":
            return _reply(context, "email_provided", text, action=action)
        renewed = replace(pending, asked_at=len(context.conversation))
        return _reply(
            context, "email_provided", text, changes=SessionChanges(pending=renewed), action=action
        )

    def _confirm(self, context: TurnContext, draft: TicketDraft) -> TurnOutcome:
        """Hand the confirmed draft version to the confirmation gate and report the outcome."""
        if self._gate is None:
            return _reply(context, "draft_confirm", CREATION_UNAVAILABLE)
        result = self._gate.confirm(draft)
        intent: Intent = "draft_confirm"
        match result.outcome:
            case "created" | "already_created":
                if result.key is None or result.url is None:  # never success without a key
                    raise RuntimeError("the confirmation gate reported success without a key")
                done = TicketResult(
                    "created", result.reference, draft.title, key=result.key, url=result.url
                )
                template = CREATED if result.outcome == "created" else ALREADY_CREATED
                text = template.format(key=result.key, url=result.url, reference=result.reference)
                changes = SessionChanges(clear_draft=True, ticket_result=done)
                return _reply(
                    context, intent, text, changes=changes, action=f"ticket_{result.outcome}"
                )
            case "uncertain":
                # Locked: the draft leaves editing, so it can't be confirmed into a duplicate.
                locked = TicketResult("uncertain", result.reference, draft.title)
                changes = SessionChanges(clear_draft=True, ticket_result=locked)
                text = UNCERTAIN.format(reference=result.reference)
                return _reply(context, intent, text, changes=changes, action="ticket_uncertain")
            case "in_progress":
                return _reply(context, intent, IN_PROGRESS, action="ticket_in_progress")
            case "failed":
                kind = result.error_kind or "unavailable"
                wait = round(result.retry_after) if result.retry_after else 60
                text = FAILED.get(kind, FAILED["unavailable"]).format(wait=wait)
                return _reply(context, intent, _show(draft, text), action=f"ticket_failed_{kind}")

    def wants_check_again(self, context: TurnContext, classification: IntentResult | None) -> bool:
        """A typed "check again" while an unconfirmed Ticket is shown (same as the button)."""
        result = context.ticket_result
        if result is None or result.status != "uncertain" or classification is None:
            return False
        if classification.intent not in ("status_check", "draft_confirm", "ticket_request"):
            return False
        return _CHECK_AGAIN.search(context.message) is not None

    def _check_again(self, context: TurnContext) -> TurnOutcome:
        """The uncertain card's "Check again": look for the Ticket by reference (ticket 08)."""
        result = context.ticket_result
        if self._gate is None or result is None or result.status != "uncertain":
            return _reply(context, "draft_confirm", NOTHING_TO_CHECK)
        checked = self._gate.reconcile(result.reference)
        if checked.outcome in ("created", "already_created") and checked.key and checked.url:
            done = TicketResult(
                "created", result.reference, result.title, key=checked.key, url=checked.url
            )
            text = FOUND_AFTER_CHECK.format(
                key=checked.key, url=checked.url, reference=result.reference
            )
            return _reply(
                context,
                "draft_confirm",
                text,
                changes=SessionChanges(ticket_result=done),
                action="ticket_reconciled",
            )
        text = STILL_UNCERTAIN.format(reference=result.reference)
        return _reply(context, "draft_confirm", text, action="ticket_still_uncertain")

    def _stale(self, context: TurnContext, intent: Intent) -> TurnOutcome:
        done = context.ticket_result
        if context.draft is None and intent == "draft_confirm" and done is not None:
            if done.status == "created" and done.key and done.url:
                text = ALREADY_CREATED.format(key=done.key, url=done.url)
            else:
                text = UNCERTAIN.format(reference=done.reference)
            return _reply(context, intent, text, action="ticket_repeat_refused")
        if context.draft is None and intent == "draft_confirm":
            return _reply(context, intent, NO_DRAFT_TO_CONFIRM, action="draft_stale")
        if context.draft is None:
            return _reply(context, intent, NO_DRAFT_TO_EDIT, action="draft_stale")
        return _reply(context, intent, _show(context.draft, STALE_DRAFT), action="draft_stale")


def _single_valid_email(message: str) -> str | None:
    found = emails_in(message)
    return found[0] if len(found) == 1 and is_valid_email(found[0]) else None


def next_pending(
    pending: PendingTicket | None, changes: SessionChanges | None
) -> PendingTicket | None:
    """The pending Ticket question after a turn. A question about the email waits through
    unrelated messages (D-11 interruptions); "what should the ticket be about?" only lasts for
    the Employee's next message, so a later unrelated message is never drafted."""
    if changes is not None and changes.clear_pending:
        return None
    if changes is not None and changes.pending is not None:
        return changes.pending
    if pending is not None and pending.step in ("detail", "category"):
        return None
    return pending
