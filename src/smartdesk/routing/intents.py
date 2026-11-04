"""The Intent Classifier (ADR-0006, D-20).

One structured model call returns a label from a fixed set; ordinary code routes on it. Labels
are added ticket by ticket. One intent per message; handling several intents in one message is
P1 (ticket 26).

The same call also returns the message's `domain` (IT, HR, both or neither), the per-domain
`sub_questions` of a mixed question, and a `sensitive` hint (tickets 18 and 33). These only
choose a route: the IT and HR agents and the Safety and Confidentiality handling make their own
checks, and an uncertain sensitive case always takes the confidential route (ADR-0005).

The same call returns `search_query`: the latest question rewritten as a standalone question,
so follow-ups such as "can they be carried forward?" can be retrieved. It is only a search
query: never shown to the Employee and never a source of facts. The Employee's own words are
always searched as well (see `answering.engine`).
"""

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel

from smartdesk.answering.presentation import GENERIC_CLARIFYING_QUESTION
from smartdesk.conversation import Turn
from smartdesk.llm.provider import LLMProvider

Intent = Literal[
    "knowledge_base_question",
    "personal_request",
    "ticket_request",
    "email_provided",
    "draft_edit",
    "draft_cancel",
    "draft_confirm",
    "status_check",
    "safety_emergency",
    "sensitive_disclosure",
    "out_of_scope",
    "small_talk",
    "unclear",
]

# Which specialist owns the message: IT, HR (including onboarding and payroll), both, or none.
Domain = Literal["it", "hr", "mixed", "none"]

# For a ticket request: is it about the subject of SmartDesk's previous answer or offer?
TicketTopic = Literal["previous_topic", "new_problem", "unclear", "none"]

CLASSIFIER_INSTRUCTIONS = """Classify the employee's latest message for NovaTech's IT and HR
help desk.

"intent" is exactly one of:
- "knowledge_base_question": a general question about IT support, HR policies, onboarding,
  or payroll and compensation (for example passwords, VPN, leave, reimbursements, payday,
  benefits) that the company's policies and guides can answer.
- "personal_request": the employee asks SmartDesk to look up their own records or to perform
  an action on a company system for them, for example "How many sick days do I have left?",
  "What was my last salary?", "Reset my VPN password for me" or "Approve my leave". Questions
  about policy or about how to do something yourself are "knowledge_base_question", even when
  they say "my" or "I": for example "How many sick days do I get?", "How do I reset my
  password?" or "How do I apply for leave?".
- "ticket_request": the employee asks for a support ticket or a person from the IT or HR team,
  says the issue is still unresolved or the steps they were given didn't work, or says yes
  to SmartDesk's offer to create a ticket.
- "email_provided": the message mainly gives or changes the employee's email address, for
  example "it's jane.doe@novatech.example" or "use my other email instead".
- "draft_edit": a Ticket Draft is waiting for review and the employee asks to change it, for
  example "make it high priority", "change the title" or "add that it started on Monday".
- "draft_confirm": a Ticket Draft is waiting for review and the employee clearly approves
  sending it exactly as it is, for example "yes, submit it", "looks good, create the ticket".
  If they approve and ask for any change in the same message ("yes, but make it urgent"), it
  is "draft_edit" instead.
- "draft_cancel": the employee wants to cancel or discard the Ticket Draft or stop creating a
  ticket, for example "cancel that", "never mind, don't raise it".
- "status_check": the employee asks about their existing support tickets: their status,
  updates, or whether anyone looked at them (for example "what's the status of my ticket?",
  "did anyone look at my VPN issue?"). Choosing from a ticket list SmartDesk just showed
  ("the second one", "SD-4", "show more") is also "status_check".
- "safety_emergency": someone may be in immediate danger: self-harm or suicidal thoughts,
  violence or threats of violence, a medical emergency, fire. This comes before every other
  label, even while a Ticket Draft is waiting.
- "sensitive_disclosure": the employee discloses that they experienced or witnessed
  harassment (including sexual harassment), discrimination, bullying, retaliation, abuse,
  a whistleblowing concern, a sensitive health matter or a serious grievance, directly or
  indirectly (for example "I don't feel comfortable around my manager after what he said").
  Asking about a policy ("What is the anti-harassment policy?", "How do I report a concern
  confidentially?") is "knowledge_base_question", and routine HR issues ("my salary was short",
  "my leave wasn't approved") are not sensitive disclosures. This comes before draft labels.
- "out_of_scope": a request unrelated to NovaTech IT, HR, onboarding or payroll (for example
  sports scores, the weather, general trivia, coding help or personal advice).
- "small_talk": a greeting, thanks, goodbye or other pleasantry with no question in it,
  including a short reply to SmartDesk's previous message such as "ok" or "no thanks".
- "unclear": you can't tell what the employee is asking about, even using earlier messages.

"search_query": for "knowledge_base_question" and "personal_request" only, the latest question
rewritten as one standalone question, resolving words like "it", "they" or "that" from earlier
messages in this conversation. Use only words and topics that appear in the conversation. Do not
answer the question, and do not add facts, numbers, names, assumptions or new topics. If the
question is already standalone, repeat it. For "personal_request", write instead the general
self-service question behind the request, for example "How many sick days do I have left?"
becomes "How do I check my sick leave balance?" and "Reset my VPN password" becomes "How do I
reset my VPN password?". For "status_check", the ticket key or topic the employee refers to
(for example "SD-3" or "VPN issue"), or an empty string. For other intents, return an empty
string.

"ticket_topic": for "ticket_request" only, what the ticket would be about:
- "previous_topic": the subject of SmartDesk's previous answer or offer, for example "yes",
  "please do", "I tried that and it didn't work" or "the portal still won't load". This
  includes describing how SmartDesk's suggested steps failed, even with new details such as an
  error message ("I tried that and it says my account is locked").
- "new_problem": a different problem the employee describes in this message, for example
  "raise a ticket: my laptop screen is cracked" after an answer about leave.
- "unclear": you can't tell which of the two it is.
For other intents, return "none".

"domain": which specialist owns the message: "it" (devices, accounts, passwords, VPN, software,
email, access, IT equipment), "hr" (leave, policies, benefits, conduct, onboarding paperwork and
first-week HR steps, payroll, payslips, reimbursements, compensation), "mixed" when the message
asks about both an IT topic and an HR topic, or "none" (greetings, out of scope, status checks,
draft actions, emails). For a short follow-up, use the domain of the topic it continues.

"sub_questions": for "mixed" only, one standalone question per domain, using only the
employee's words and topics (for example [{"domain": "it", "question": "How do I set up the
VPN?"}, {"domain": "hr", "question": "How do I request time off?"}]). Otherwise an empty list.

"sensitive": true if the message might involve one of the sensitive matters listed under
"sensitive_disclosure", even when you chose another intent or are unsure; otherwise false.
Asking about a policy on its own is false.

An earlier message shown as "[A sensitive message was withheld here.]" was already
handled confidentially: judge only the latest message on its own merits."""

CLARIFYING_QUESTION = GENERIC_CLARIFYING_QUESTION


class SubQuestion(BaseModel):
    """One domain's part of a mixed question, as a standalone question."""

    domain: Literal["it", "hr"]
    question: str


class IntentResult(BaseModel):
    intent: Intent
    search_query: str
    ticket_topic: TicketTopic
    domain: Domain
    sub_questions: list[SubQuestion]
    sensitive: bool


DRAFT_PENDING_NOTE = """

A Ticket Draft is currently waiting for the employee's review. Approving it unchanged is
"draft_confirm", requests to change it are "draft_edit" and requests to drop it are
"draft_cancel"; unrelated questions keep their own intent."""


DETAIL_QUESTION_NOTE = """

SmartDesk has just asked what the ticket should be about. A reply that describes a problem or
request is "ticket_request" with "ticket_topic" "new_problem"; "never mind" or "cancel" is
"draft_cancel"; an unrelated question keeps its own intent."""


def classify(
    llm: LLMProvider,
    conversation: Sequence[Turn],
    *,
    draft_pending: bool = False,
    ticket_question_pending: bool = False,
) -> IntentResult:
    instructions = (
        CLASSIFIER_INSTRUCTIONS
        + (DRAFT_PENDING_NOTE if draft_pending else "")
        + (DETAIL_QUESTION_NOTE if ticket_question_pending else "")
    )
    return llm.structured(conversation, IntentResult, instructions=instructions)
