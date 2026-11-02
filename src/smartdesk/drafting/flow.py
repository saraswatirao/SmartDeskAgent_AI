"""The drafting conversation (ticket 06, D-04, D-11, D-23, ADR-0002).

Handles ticket requests (typed, or by accepting an Escalation Offer), the Employee's email,
typed and draft-card edits, and cancelling. Every reply is fixed wording plus the draft's own
fields; the only model calls are the draft proposal and reading a typed edit
(`drafting.generation`). Nothing here can create a Ticket: confirming the current draft version
is the confirmation gate's job (ticket 07).
"""

from collections.abc import Callable
from dataclasses import replace

from smartdesk.conversation import Turn
from smartdesk.drafting.emails import emails_in, is_valid_email
from smartdesk.drafting.generation import propose_draft, requested_changes
from smartdesk.drafting.models import (
    FIELD_LABELS,
    Action,
    DraftChanges,
    DraftField,
    PendingTicket,
    StaleDraftError,
    TicketDraft,
    apply_changes,
    check_current,
    new_draft,
    problems,
)
from smartdesk.llm.provider import LLMProvider
from smartdesk.routing.intents import Intent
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
DRAFT_OUTRO = "You can tell me what to change, edit it on the draft card, or cancel it."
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
    """The draft as text, for the conversation history and text-only clients."""
    category = draft.category + (
        " (please check: this could be IT or HR)" if draft.category_uncertain else ""
    )
    return (
        f"**Title:** {draft.title}\n\n"
        f"**Category:** {category}\n\n"
        f"**Priority:** {draft.priority}\n\n"
        f"**Email:** {draft.email}\n\n"
        f"**Description:**\n\n{draft.description}"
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
    return TurnOutcome(
        Turn(role="assistant", content=text),
        intent,
        request=request,
        changes=changes,
        ticket_action=action,
    )


def _show(draft: TicketDraft, lead: str) -> str:
    return f"{lead}\n\n{render_draft(draft)}\n\n{DRAFT_OUTRO}"


def _changed_summary(draft: TicketDraft, changed: tuple[DraftField, ...]) -> str:
    parts = []
    for name in changed:
        if name in ("category", "priority", "email"):
            parts.append(f"{FIELD_LABELS[name]} → {getattr(draft, name)}")
        else:
            parts.append(FIELD_LABELS[name])
    return "I've updated the " + ", ".join(parts) + "."


class DraftingFlow:
    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    # --- intents ------------------------------------------------------------------------------

    def responders(self) -> dict[Intent, Callable[[TurnContext], TurnOutcome]]:
        return {
            "ticket_request": self.ticket_request,
            "email_provided": self.email_provided,
            "draft_edit": self.typed_edit,
            "draft_cancel": self.cancel,
        }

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
        if context.pending is not None and context.pending.step == "detail":
            # The reply to "what should the ticket be about?", recognised by the classifier.
            return self._begin(context, UnresolvedRequest(context.message), has_context=True)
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
                changes=SessionChanges(email=email, draft=draft),
                action="draft_email_changed",
            )
        return _reply(
            context,
            "email_provided",
            EMAIL_SAVED.format(email=email),
            changes=SessionChanges(email=email),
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
        if changes.email is not None and not is_valid_email(changes.email):
            return _reply(context, intent, _show(draft, INVALID_EMAIL), action="email_invalid")
        problem = problems(changes)
        if problem is not None:
            return _reply(context, intent, _show(draft, problem), action="draft_edit_refused")
        if changes.email is not None:
            changes = replace(changes, email=changes.email.strip().lower())
        updated, changed = apply_changes(draft, changes)
        if not changed:
            unclear = changes == DraftChanges()
            return _reply(
                context, intent, _show(draft, EDIT_UNCLEAR if unclear else NOTHING_CHANGED)
            )
        email_change = changes.email if "email" in changed else None
        return _reply(
            context,
            intent,
            _show(updated, _changed_summary(updated, changed)),
            changes=SessionChanges(email=email_change, draft=updated),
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

    def _stale(self, context: TurnContext, intent: Intent) -> TurnOutcome:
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
    if pending is not None and pending.step == "detail":
        return None
    return pending
