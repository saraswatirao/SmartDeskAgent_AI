"""The Intent Classifier (ADR-0006, D-20).

One structured model call returns a label from a fixed set; ordinary code routes on it. Labels
are added ticket by ticket; status checks, Sensitive Disclosures and Safety Emergencies come in
later tickets. One intent per message for now; handling several intents in one message is P1
(ticket 26).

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
    "out_of_scope",
    "small_talk",
    "unclear",
]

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
reset my VPN password?". For other intents, return an empty string.

"ticket_topic": for "ticket_request" only, what the ticket would be about:
- "previous_topic": the subject of SmartDesk's previous answer or offer, for example "yes",
  "please do", "I tried that and it didn't work" or "the portal still won't load".
- "new_problem": a different problem the employee describes in this message, for example
  "raise a ticket: my laptop screen is cracked" after an answer about leave.
- "unclear": you can't tell which of the two it is.
For other intents, return "none"."""

CLARIFYING_QUESTION = GENERIC_CLARIFYING_QUESTION


class IntentResult(BaseModel):
    intent: Intent
    search_query: str
    ticket_topic: TicketTopic


def classify(llm: LLMProvider, conversation: Sequence[Turn]) -> IntentResult:
    return llm.structured(conversation, IntentResult, instructions=CLASSIFIER_INSTRUCTIONS)
