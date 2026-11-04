"""Mixed IT and HR questions (ticket 33): each agent answers its own part, then one reply.

The classifier splits the message into one standalone question per domain. The IT Agent
answers the IT part from the IT guides and the HR Agent the HR part from the HR guides, each on
a conversation whose latest message is just that part, so neither answers (or claims it can't
answer) the other's half. The two answers are merged deterministically: texts in order, every
Citation once, Answer Coverage combined, and any unanswered part named in the Employee's words,
so the usual Escalation Offer follows when a part falls short. A message that turns out to have
only one part goes to that agent alone.
"""

from dataclasses import replace

from smartdesk.agents.base import Progress, as_question, merge, scoped
from smartdesk.agents.hr_agent import HRAgent
from smartdesk.agents.it_agent import ITAgent
from smartdesk.routing.responders import TurnContext, TurnOutcome, answered


def answer_mixed(
    it: ITAgent, hr: HRAgent, context: TurnContext, progress: Progress = None
) -> TurnOutcome:
    parts = {sub.domain: sub.question.strip() for sub in context.classification.sub_questions}
    it_question, hr_question = parts.get("it", ""), parts.get("hr", "")
    if not hr_question:
        return it.handle(context, progress)
    if not it_question:
        return hr.handle(context, progress)
    conversation = context.conversation
    merged = merge(
        [
            (
                it_question,
                it.answer_question(scoped(conversation, it_question), it_question, progress),
            ),
            (
                hr_question,
                hr.answer_question(scoped(conversation, hr_question), hr_question, progress),
            ),
        ]
    )
    return replace(answered(merged, as_question(context), merged.text), agent="mixed")
