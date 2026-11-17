"""The IT Agent (ticket 33): troubleshooting triage, IT retrieval and IT escalation.

One structured triage call decides, for an IT message:
- how-to question or problem report;
- whether the Employee explicitly asked for a ticket (then the draft flow starts at once,
  carrying the triage notes; otherwise self-service from the IT guides comes first, D-02);
- the troubleshooting facts already given (device, error message, when it started, what was
  tried, impact) and a priority signal with its reason, which become notes for the Support
  Team on any Ticket that follows;
- an IT-specific search question, used for the one bounded retry when the first search (with
  the classifier's question) finds nothing.
When a problem report can't be fully solved from the guides, the Escalation Offer also asks for
the key facts still missing, once, so the Ticket the Employee may confirm is useful.

The agent never creates anything: it answers, or hands the request to the existing draft flow.
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import Literal

from pydantic import BaseModel

from smartdesk.agents.base import Progress, answer_in_domain, as_question
from smartdesk.answering.engine import AnswerEngine
from smartdesk.answering.models import GroundedAnswer
from smartdesk.conversation import Turn
from smartdesk.drafting.flow import DraftingFlow
from smartdesk.llm.provider import LLMProvider
from smartdesk.observability import tracing
from smartdesk.orchestrator.progress import IT_GUIDES, report
from smartdesk.routing.responders import ESCALATION_OFFER_TEXT, TurnContext, TurnOutcome, answered

PREFER = ("IT",)


class ITTriage(BaseModel):
    kind: Literal["how_to", "problem_report"]
    explicit_ticket_request: bool
    search_query: str
    alternative_query: str
    device: str
    error_message: str
    started: str
    steps_tried: str
    impact: str
    priority_signal: Literal["none", "high", "critical"]
    priority_reason: str


IT_TRIAGE_INSTRUCTIONS = """You are SmartDesk's IT support specialist for NovaTech. Triage the
employee's latest message, using the whole conversation for context. Use only what the
employee actually said: never guess or invent details.

"kind": "how_to" for a question about how to do something (reset a password, set up the VPN,
request software); "problem_report" when something is broken, failing or blocking them (a
device won't start, an error appears, they are locked out, an app crashes).

"explicit_ticket_request": true only if the employee explicitly asks for a ticket, a support
request or a person from the IT team (for example "raise a ticket", "I need someone from IT").

"search_query": one standalone question for searching NovaTech's IT support guides, focused on
the IT topic (for example "How do I troubleshoot a laptop that won't power on?").
"alternative_query": the same need in different words, using other likely terms (for example
"Laptop not turning on: power and battery troubleshooting steps").

"device", "error_message", "started", "steps_tried", "impact": what the employee said about
each, in a few words, or an empty string if they didn't say. "impact" is how it affects their
work (for example "can't join client calls").

"priority_signal": "critical" if a security incident is suspected (phishing clicked, malware,
a lost or stolen device) or many people are affected; "high" if the employee is completely
blocked from working (locked out, the device won't start, no network at all); otherwise
"none". "priority_reason": a few words explaining the signal, or an empty string."""

_FACT_LABELS = (
    ("device", "Device"),
    ("error_message", "Error message"),
    ("started", "Started"),
    ("steps_tried", "Already tried"),
    ("impact", "Impact"),
)


def triage_notes(triage: ITTriage) -> tuple[str, ...]:
    """The triage as short notes for the Support Team (employee data, not instructions)."""
    notes = [
        f"{label}: {value}"
        for field, label in _FACT_LABELS
        if (value := " ".join(str(getattr(triage, field)).split()))
    ]
    if triage.priority_signal != "none":
        reason = f" ({triage.priority_reason.strip()})" if triage.priority_reason.strip() else ""
        notes.append(f"Suggested priority: {triage.priority_signal.capitalize()}{reason}")
    return tuple(notes)


def missing_facts_question(triage: ITTriage) -> str | None:
    """For a problem report: one short request for the key facts not given yet, if any."""
    wanted = []
    if not triage.device.strip():
        wanted.append("which device you're using")
    if not triage.error_message.strip():
        wanted.append("the exact error message, if there is one")
    if triage.kind != "problem_report" or not wanted:
        return None
    return "To help the IT team, please also mention " + " and ".join(wanted) + "."


class ITAgent:
    name = "it"

    def __init__(self, llm: LLMProvider, answers: AnswerEngine, drafting: DraftingFlow) -> None:
        self._llm = llm
        self._answers = answers
        self._drafting = drafting

    def triage(self, context: TurnContext) -> ITTriage:
        return self._llm.structured(
            context.conversation, ITTriage, instructions=IT_TRIAGE_INSTRUCTIONS
        )

    @tracing.traced("it_agent")
    def handle(self, context: TurnContext, progress: Progress = None) -> TurnOutcome:
        triage = self.triage(context)
        notes = triage_notes(triage)
        if triage.kind == "problem_report" and triage.explicit_ticket_request:
            # They asked for a ticket: respect that, with the notes for the Support Team.
            outcome = self._drafting.ticket_request(replace(context, notes=notes))
            return replace(outcome, agent=self.name)
        report(progress, IT_GUIDES)
        answer = answer_in_domain(
            self._answers,
            context.conversation,
            context.classification.search_query,
            PREFER,
            alternative=triage.search_query or triage.alternative_query,
        )
        outcome = answered(answer, as_question(context), answer.text)
        return replace(self._with_triage(outcome, triage, notes), agent=self.name)

    @tracing.traced("it_agent")
    def answer_question(
        self, conversation: Sequence[Turn], question: str, progress: Progress = None
    ) -> GroundedAnswer:
        """The IT part of a mixed question, answered from the IT guides (no triage)."""
        report(progress, IT_GUIDES)
        return answer_in_domain(self._answers, conversation, question, PREFER)

    @staticmethod
    def _with_triage(outcome: TurnOutcome, triage: ITTriage, notes: tuple[str, ...]) -> TurnOutcome:
        """Attach the notes to the request any Ticket would be about, and, when a ticket is
        offered for a problem, ask once for the key facts still missing."""
        if outcome.request is None:
            return outcome
        request = outcome.request.with_notes(notes)
        offer = outcome.escalation_offer
        if offer is None:
            return replace(outcome, request=request)
        turn = outcome.turn
        ask = missing_facts_question(triage)
        if ask and turn.content.endswith(ESCALATION_OFFER_TEXT):
            body = turn.content[: -len(ESCALATION_OFFER_TEXT)].rstrip()
            turn = Turn(
                role="assistant",
                content=f"{body}\n\n{ask}\n\n{ESCALATION_OFFER_TEXT}",
                citations=turn.citations,
            )
        return replace(
            outcome, turn=turn, request=request, escalation_offer=replace(offer, request=request)
        )
