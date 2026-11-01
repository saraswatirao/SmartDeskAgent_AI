"""The Intent Classifier (ADR-0006, D-20).

One structured model call returns a label from a fixed set; ordinary code routes on it. Labels
are added by later tickets (ticket requests, status checks, Personal Requests, Out-of-Scope
Requests, Sensitive Disclosures, Safety Emergencies). One intent per message for now; handling
several intents in one message is P1 (ticket 26).

The same call returns `search_query`: the latest question rewritten as a standalone question,
so follow-ups such as "can they be carried forward?" can be retrieved. It is only a search
query: never shown to the Employee and never a source of facts. The Employee's own words are
always searched as well (see `answering.engine`).
"""

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel

from smartdesk.conversation import Turn
from smartdesk.llm.provider import LLMProvider

Intent = Literal["knowledge_base_question", "small_talk", "unclear"]

CLASSIFIER_INSTRUCTIONS = """Classify the employee's latest message for NovaTech's IT and HR
help desk.

"intent" is exactly one of:
- "knowledge_base_question": a question or request about IT support, HR policies, onboarding,
  or payroll and compensation (for example passwords, VPN, leave, reimbursements, payday,
  benefits).
- "small_talk": a greeting, thanks, goodbye or other pleasantry with no question in it.
- "unclear": you can't tell what the employee is asking about, even using earlier messages.

"search_query": for "knowledge_base_question" only, the latest question rewritten as one
standalone question, resolving words like "it", "they" or "that" from earlier messages in this
conversation. Use only words and topics that appear in the conversation. Do not answer the
question, and do not add facts, numbers, names, assumptions or new topics. If the question is
already standalone, repeat it. For other intents, return an empty string."""

CLARIFYING_QUESTION = (
    "I'd like to help, but I'm not sure what you're asking about. "
    "Could you tell me a little more about what you need help with?"
)


class IntentResult(BaseModel):
    intent: Intent
    search_query: str


def classify(llm: LLMProvider, conversation: Sequence[Turn]) -> IntentResult:
    return llm.structured(conversation, IntentResult, instructions=CLASSIFIER_INSTRUCTIONS)
