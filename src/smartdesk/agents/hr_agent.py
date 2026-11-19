"""The HR Agent (tickets 33 and 18): HR, onboarding and payroll retrieval, the screen for
Sensitive Disclosures, the confidential route, and routine HR escalation.

One structured screening call decides, for an HR message or any message that might be
sensitive:
- "policy_question": answered normally from the HR guides with Citations, even about
  harassment or reporting a concern (story 50);
- "routine_issue": a payroll, leave or benefits problem: answered from the guides, with the
  usual Escalation Offer when they fall short (AC-E5);
- "sensitive_disclosure", or "uncertain" when a disclosure is reasonably possible: the
  confidential route (ADR-0005, AC-E1, AC-E2). No further details are asked for, no ticket is
  offered or created, the channels come from approved Knowledge Base content, and the message
  is withheld from every later turn so it can never reach a Ticket Draft (AC-E4).
The screen also gives an HR-specific search question for the one bounded retry. The HR
Agent's screen is the specialist's decision: a classifier "sensitive_disclosure" label is
screened too, and stays confidential when the screen isn't sure or the message itself has
sensitive words (see the orchestrator). When the label and the screen disagree about a
message without such words, the HR Agent takes one second look (`recheck`) that knows about
the disagreement, and any doubt there is confidential too (ADR-0005 §6). A routine HR issue
the classifier mislabels is still cleared, so it isn't misrouted (AC-E5).
The confidential route never promises anonymity or confidentiality beyond what the
documented channels provide.
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import Literal

from pydantic import BaseModel

from smartdesk.agents.base import Progress, answer_in_domain, as_question
from smartdesk.answering.engine import AnswerEngine
from smartdesk.answering.models import GroundedAnswer
from smartdesk.conversation import Turn
from smartdesk.llm.provider import LLMProvider
from smartdesk.observability import tracing
from smartdesk.orchestrator.progress import CONFIDENTIAL, HR_GUIDES, report
from smartdesk.routing.responders import SessionChanges, TurnContext, TurnOutcome, answered

PREFER = ("HR",)

ScreenKind = Literal["policy_question", "routine_issue", "sensitive_disclosure", "uncertain"]


class HRScreen(BaseModel):
    kind: ScreenKind
    search_query: str
    alternative_query: str


HR_SCREEN_INSTRUCTIONS = """You are SmartDesk's HR specialist for NovaTech (HR policies,
onboarding, payroll and compensation). Screen the employee's latest message, using the whole
conversation for context.

"kind":
- "policy_question": a question about a policy, a process or how to do something, including
  questions about sensitive topics in general ("What is the anti-harassment policy?", "How do
  I report a concern confidentially?", "Is there a whistleblowing policy?").
- "routine_issue": an ordinary HR, onboarding or payroll problem ("my salary was short this
  month", "my leave request wasn't approved", "I haven't received my offer letter").
- "sensitive_disclosure": the employee says they experienced or witnessed harassment
  (including sexual harassment), discrimination, bullying, retaliation, abuse, a
  whistleblowing concern, a sensitive health matter or a serious grievance, directly or
  indirectly ("I don't feel comfortable around my manager after what he said at the offsite",
  "a colleague keeps touching me and I want it to stop"), even when it's mentioned in passing
  next to another request.
- "uncertain": you can't rule out a sensitive disclosure.

"search_query": one standalone question for searching NovaTech's HR, onboarding and payroll
guides, using only the employee's words and topics (for a sensitive disclosure, a general
question about how to raise such a concern, without any personal details).
"alternative_query": the same need in different words, using other likely terms.

An earlier message shown as "[A sensitive message was withheld here.]" was already
handled confidentially: judge only the latest message on its own merits."""

RECHECK_NOTE = """

Look again carefully: another check flagged this message as a possible sensitive
disclosure, and a first screen disagreed. An ordinary payroll, leave, benefits or onboarding
problem ("my salary was short this month", "my leave request wasn't approved") is still a
"routine_issue", and a question about a policy is still a "policy_question". But if the
employee may be describing harassment, discrimination, bullying, retaliation, abuse, a
whistleblowing concern, a sensitive health matter or a serious grievance, even indirectly or
in passing, answer "sensitive_disclosure", or "uncertain" if you can't rule it out."""

CONFIDENTIAL_QUERY = (
    "How can an employee raise a concern such as harassment, discrimination or a grievance "
    "confidentially at NovaTech? Include the alternative reporting route when the concern "
    "is about the employee's HR business partner: how can they use NovaTech Speak Up or "
    "ask the HR helpdesk to direct the grievance to another HR business partner?"
)
CONFIDENTIAL_LEAD = (
    "I'm sorry you're dealing with this. I won't ask you for details here, and I won't put "
    "this in a support ticket, because tickets can be seen by the wider support team. "
    "NovaTech has dedicated channels for concerns like this:"
)
CONFIDENTIAL_NO_TICKET = (
    "I can't put this in a support ticket, because tickets can be seen by the wider support "
    "team. Please use NovaTech's dedicated channels for concerns like this instead:"
)
CONFIDENTIAL_FALLBACK = (
    "Please use NovaTech's Speak Up line. If your concern is about your HR business partner, "
    "ask the HR helpdesk to direct you to another HR business partner. These channels are "
    "described in NovaTech's HR policies."
)
CONFIDENTIAL_LIMITS = (
    "What each channel can keep confidential is set out in its policy, so please check that "
    "before you share details. If you also need help with something else, such as an IT "
    "problem, just describe that part and I can help."
)

SENSITIVE_KINDS: frozenset[ScreenKind] = frozenset({"sensitive_disclosure", "uncertain"})


class HRAgent:
    name = "hr"

    def __init__(self, llm: LLMProvider, answers: AnswerEngine) -> None:
        self._llm = llm
        self._answers = answers

    @tracing.traced("hr_agent_screen")
    def screen(self, context: TurnContext) -> HRScreen:
        return self._llm.structured(
            context.conversation, HRScreen, instructions=HR_SCREEN_INSTRUCTIONS
        )

    def recheck(self, context: TurnContext) -> HRScreen:
        """The one second look when the classifier and the first screen disagree."""
        return self._llm.structured(
            context.conversation, HRScreen, instructions=HR_SCREEN_INSTRUCTIONS + RECHECK_NOTE
        )

    @tracing.traced("hr_agent")
    def handle(self, context: TurnContext, progress: Progress = None) -> TurnOutcome:
        """An HR message: screened first, then answered or routed confidentially."""
        screen = self.screen(context)
        if screen.kind in SENSITIVE_KINDS:
            return self.confidential(progress)
        return self.answer(context, screen, progress)

    def answer(
        self, context: TurnContext, screen: HRScreen, progress: Progress = None
    ) -> TurnOutcome:
        report(progress, HR_GUIDES)
        answer = answer_in_domain(
            self._answers,
            context.conversation,
            context.classification.search_query,
            PREFER,
            alternative=screen.search_query or screen.alternative_query,
        )
        outcome = answered(answer, as_question(context), answer.text)
        return replace(outcome, agent=self.name)

    @tracing.traced("hr_agent")
    def answer_question(
        self, conversation: Sequence[Turn], question: str, progress: Progress = None
    ) -> GroundedAnswer:
        """The HR part of a mixed question, answered from the HR guides."""
        report(progress, HR_GUIDES)
        return answer_in_domain(self._answers, conversation, question, PREFER)

    def confidential(
        self, progress: Progress = None, *, lead: str = CONFIDENTIAL_LEAD
    ) -> TurnOutcome:
        """The confidential route: the channels from the approved HR guides, cited. The
        model never sees the disclosure: it answers only the fixed general question."""
        report(progress, CONFIDENTIAL)
        question = [Turn(role="employee", content=CONFIDENTIAL_QUERY)]
        answer = self._answers.answer(question, CONFIDENTIAL_QUERY, prefer=PREFER)
        found = answer.coverage in ("answered", "partially_answered") and answer.citations
        channels = answer.text if found else CONFIDENTIAL_FALLBACK
        return TurnOutcome(
            Turn(
                role="assistant",
                content=f"{lead}\n\n{channels}\n\n{CONFIDENTIAL_LIMITS}",
                citations=answer.citations if found else (),
            ),
            "sensitive_disclosure",
            retrieved_chunk_ids=answer.retrieved_chunk_ids,
            cited_chunk_ids=answer.cited_chunk_ids if found else (),
            ticket_action="confidential_route",
            changes=SessionChanges(mark_sensitive=True),
            agent=self.name,
        )
