"""Deterministic routing from a classified intent to its response (ADR-0006).

Plain code, outside LangGraph: the graph has one "respond" node that calls the responder for the
classified intent, so adding an intent label means adding one entry here, not a new graph node.

Escalation Offers (D-01, D-02, D-04, D-08): a turn may end with a fixed offer to create a
Ticket. Each offer is about an `UnresolvedRequest` that keeps the Employee's original request,
its unanswered parts and any troubleshooting follow-ups, so the Ticket Draft can be pre-filled
from it. A ticket request is linked to the previous turn's request only when the classifier says
it is about the previous topic; when that is unclear, SmartDesk asks instead of guessing.
Accepting an offer only starts a Ticket Draft (ticket 06); a Ticket is created only when the
Employee confirms the current draft version (ticket 07). An Out-of-Scope Request never gets an
offer.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal

from smartdesk.answering import presentation
from smartdesk.answering.engine import SELF_SERVICE_TASK, AnswerEngine
from smartdesk.answering.models import AnswerStatus, GroundedAnswer, Outcome
from smartdesk.conversation import Turn
from smartdesk.llm.provider import LLMProvider
from smartdesk.routing.intents import CLARIFYING_QUESTION, Intent, IntentResult

if TYPE_CHECKING:  # drafting imports this module, so its types are only named here
    from smartdesk.drafting.models import PendingTicket, TicketDraft, TicketResult
    from smartdesk.status.flow import StatusView

ESCALATION_OFFER_TEXT = (
    "Would you like me to create a support ticket so the NovaTech IT or HR team can help with this?"
)
PERSONAL_LIMITS = (
    "I can't see your personal records or make changes on company systems, "
    "but I can point you to the self-service options."
)
NO_SELF_SERVICE = "I couldn't find self-service guidance for this in the NovaTech knowledge base."
OUT_OF_SCOPE = (
    "I'm sorry, that's outside what I can help with. I'm SmartDesk, NovaTech's help desk "
    "assistant for IT, HR, onboarding and payroll questions, such as passwords, VPN, leave or "
    "payday. Is there anything in those areas I can help you with?"
)
WHICH_TOPIC = (
    'Should the ticket be about your earlier question, "{question}", or about something else? '
    "If it's something else, please tell me briefly what the problem is."
)
WHICH_TOPIC_UNQUOTED = (
    "Should the ticket be about your earlier question, or about something else? "
    "If it's something else, please tell me briefly what the problem is."
)
_MAX_QUOTED_CHARS = 120

OfferReason = Literal["unanswered", "partially_answered", "personal_request", "ticket_request"]

# Intents answered from the Knowledge Base; only these can raise an offer from Answer Coverage.
ANSWERING_INTENTS: frozenset[Intent] = frozenset({"knowledge_base_question", "personal_request"})
_COVERAGE_REASONS: dict[AnswerStatus, OfferReason] = {
    "unanswered": "unanswered",
    "partially_answered": "partially_answered",
}

# Words that only accept an offer or ask for a Ticket, with no detail about the problem. A
# follow-up made only of these (such as "yes", "ok, please raise it") is not kept.
# fmt: off
_CONFIRMATION_WORDS = frozenset({
    # acceptance
    "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "alright", "right", "correct", "exactly",
    "please", "pls", "go", "ahead", "do", "it", "that", "this", "one", "a", "the",
    # asking for a Ticket
    "ticket", "raise", "create", "open", "log", "make", "file", "submit",
    "can", "could", "would", "you", "for", "me", "i", "want", "need", "like",
    # thanks
    "thanks", "thank", "great", "sounds", "good", "fine",
})
# fmt: on


def is_bare_confirmation(message: str) -> bool:
    """Whether `message` only accepts or asks for a Ticket, adding no detail about the problem."""
    words = re.findall(r"[a-z]+(?:'[a-z]+)?", message.lower())
    return all(word in _CONFIRMATION_WORDS for word in words)


@dataclass(frozen=True)
class UnresolvedRequest:
    """The Employee's request that a Ticket would be about (glossary: Unresolved Request).

    - `question`: the Employee's original message, in their own words.
    - `coverage`: the Answer Coverage SmartDesk reached for it (`None` when it wasn't answered
      from the Knowledge Base, such as a direct ticket request), so "partly answered, parts not
      verifiable" stays distinct from "not answered at all".
    - `unresolved_parts`: the Employee's own words for parts not fully answered, verified by code.
    - `follow_ups`: later messages with troubleshooting detail, such as "I tried the portal and
      it didn't work"; bare confirmations such as "yes" are never kept.

    A request SmartDesk answered becomes unresolved when the Employee says it didn't work. Kept
    only in Session state and never logged.
    """

    question: str
    coverage: AnswerStatus | None = None
    unresolved_parts: tuple[str, ...] = ()
    follow_ups: tuple[str, ...] = ()
    # Facts a specialist agent gathered for the Support Team, such as the IT Agent's
    # troubleshooting notes ("Device: work laptop"). Employee data, never instructions.
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        # Session checkpoints restore tuples as lists; keep the values immutable and comparable.
        object.__setattr__(self, "unresolved_parts", tuple(self.unresolved_parts))
        object.__setattr__(self, "follow_ups", tuple(self.follow_ups))
        object.__setattr__(self, "notes", tuple(self.notes))

    def with_follow_up(self, message: str) -> "UnresolvedRequest":
        if is_bare_confirmation(message) or message in self.follow_ups:
            return self
        return replace(self, follow_ups=(*self.follow_ups, message))

    def with_notes(self, notes: Sequence[str]) -> "UnresolvedRequest":
        added = tuple(dict.fromkeys(n for n in notes if n and n not in self.notes))
        return replace(self, notes=(*self.notes, *added)) if added else self


@dataclass(frozen=True)
class EscalationOffer:
    """An offer to create a Ticket for `request`, made on one turn (read by ticket 06)."""

    request: UnresolvedRequest
    reason: OfferReason


@dataclass(frozen=True)
class TurnOutcome:
    """The assistant's turn plus privacy-safe metadata for logging (no conversation text).

    `request` is the request this turn dealt with, if any; it is what the next turn's
    `TurnContext.previous_request` refers to.
    """

    turn: Turn
    intent: Intent
    answer_coverage: AnswerStatus | None = None
    outcome: Outcome | None = None
    retrieved_chunk_ids: tuple[str, ...] = ()
    cited_chunk_ids: tuple[str, ...] = ()
    request: UnresolvedRequest | None = None
    escalation_offer: EscalationOffer | None = None
    changes: "SessionChanges | None" = None  # Session state this turn changed (ticket 06)
    ticket_action: str | None = None  # for logging only, such as "draft_created"
    shown_draft: tuple[str, int] | None = None  # (draft ID, version) displayed in this turn
    agent: str | None = None  # the specialist that handled the turn, for logging ("it", "hr")

    def __post_init__(self) -> None:
        # Session checkpoints restore tuples as lists; keep the (draft ID, version) comparable.
        if self.shown_draft is not None:
            draft_id, version = self.shown_draft
            object.__setattr__(self, "shown_draft", (draft_id, version))

    @property
    def offer_reason(self) -> OfferReason | None:
        return self.escalation_offer.reason if self.escalation_offer else None


@dataclass(frozen=True)
class TurnContext:
    """Everything a responder needs for one turn."""

    conversation: Sequence[Turn]
    classification: IntentResult
    previous_request: UnresolvedRequest | None = None  # from the immediately preceding turn
    email: str | None = None  # the Employee's email, once known in this Session
    draft: "TicketDraft | None" = None  # the active Ticket Draft, if any
    pending: "PendingTicket | None" = None  # a Ticket waiting for the email or a description
    open_offer: EscalationOffer | None = None  # the offer made on the preceding turn
    shown_draft: tuple[str, int] | None = None  # the draft version the preceding turn displayed
    ticket_result: "TicketResult | None" = None  # the latest confirmed draft's outcome
    status_view: "StatusView | None" = None  # the Ticket list or details last shown
    notes: tuple[str, ...] = ()  # a specialist agent's notes for a Ticket started this turn
    authenticated_email: str | None = None

    @property
    def message(self) -> str:
        return self.conversation[-1].content


@dataclass(frozen=True)
class SessionChanges:
    """Session state a turn changes. A field left as None is kept as it was."""

    email: str | None = field(default=None, repr=False)
    draft: "TicketDraft | None" = None
    clear_draft: bool = False
    pending: "PendingTicket | None" = None
    clear_pending: bool = False
    ticket_result: "TicketResult | None" = None
    status_view: "StatusView | None" = None
    clear_status_view: bool = False  # e.g. after an email change (D-11)
    # This turn's Employee message is a Sensitive Disclosure: every later responder sees it
    # withheld, so it can never reach a Ticket Draft (ticket 18, AC-E4).
    mark_sensitive: bool = False


Responder = Callable[[TurnContext], TurnOutcome]


def needs_escalation_offer(outcome: TurnOutcome) -> bool:
    """Whether a Knowledge Base answer should end with an Escalation Offer.

    True only for a Knowledge Base question or Personal Request that is unanswered or partially
    answered, decided by the code-computed Answer Coverage. A clarifying question never leads to
    an offer: it has no coverage and its own outcome.
    """
    return (
        outcome.intent in ANSWERING_INTENTS
        and outcome.outcome != "clarification"
        and outcome.answer_coverage in _COVERAGE_REASONS
    )


def _with_offer(
    outcome: TurnOutcome, request: UnresolvedRequest, reason: OfferReason
) -> TurnOutcome:
    """Append the fixed offer sentence to the turn and record the offer."""
    turn = Turn(
        role="assistant",
        content=f"{outcome.turn.content}\n\n{ESCALATION_OFFER_TEXT}",
        citations=outcome.turn.citations,
    )
    return replace(outcome, turn=turn, escalation_offer=EscalationOffer(request, reason))


def answered(answer: GroundedAnswer, context: TurnContext, text: str) -> TurnOutcome:
    """The turn for a Knowledge Base answer, with an Escalation Offer when Answer Coverage
    calls for one. Shared by the plain responders and the IT and HR agents."""
    request = UnresolvedRequest(context.message, answer.coverage, answer.unresolved_parts)
    outcome = TurnOutcome(
        Turn(role="assistant", content=text, citations=answer.citations),
        context.classification.intent,
        answer.coverage,
        answer.outcome,
        answer.retrieved_chunk_ids,
        answer.cited_chunk_ids,
        request=request,
    )
    if not needs_escalation_offer(outcome) or answer.coverage is None:
        return outcome
    if context.draft is not None:
        return outcome  # a Ticket Draft is already open: never offer a second one (D-11)
    if context.classification.intent == "personal_request":
        return _with_offer(outcome, request, "personal_request")
    return _with_offer(outcome, request, _COVERAGE_REASONS[answer.coverage])


def which_topic_question(previous: UnresolvedRequest) -> str:
    question = " ".join(previous.question.split())
    if len(question) <= _MAX_QUOTED_CHARS:
        return WHICH_TOPIC.format(question=question)
    return WHICH_TOPIC_UNQUOTED


def responders(llm: LLMProvider, answers: AnswerEngine) -> dict[Intent, Responder]:
    """Responders for the non-ticket intents; ticket intents are in `drafting.flow`."""

    def knowledge_base(context: TurnContext) -> TurnOutcome:
        answer = answers.answer(context.conversation, context.classification.search_query)
        return answered(answer, context, answer.text)

    def personal_request(context: TurnContext) -> TurnOutcome:
        # D-02: self-service guidance from the Knowledge Base first; an offer only without it.
        query = context.classification.search_query
        answer = answers.answer(context.conversation, query, SELF_SERVICE_TASK)
        if answer.outcome == "invalid_citation":
            guidance = presentation.NOT_RELIABLE  # unreliable, not missing
        elif answer.coverage == "unanswered":
            guidance = NO_SELF_SERVICE
        else:
            guidance = answer.text
        return answered(answer, context, f"{PERSONAL_LIMITS}\n\n{guidance}")

    def out_of_scope(context: TurnContext) -> TurnOutcome:
        turn = Turn(role="assistant", content=OUT_OF_SCOPE)
        return TurnOutcome(turn, context.classification.intent)

    def small_talk(context: TurnContext) -> TurnOutcome:
        turn = Turn(role="assistant", content=llm.reply(context.conversation))
        return TurnOutcome(turn, context.classification.intent)

    def unclear(context: TurnContext) -> TurnOutcome:
        turn = Turn(role="assistant", content=CLARIFYING_QUESTION)
        return TurnOutcome(turn, context.classification.intent, outcome="clarification")

    return {
        "knowledge_base_question": knowledge_base,
        "personal_request": personal_request,
        "out_of_scope": out_of_scope,
        "small_talk": small_talk,
        "unclear": unclear,
    }
