"""What the IT and HR agents share: domain-aware answering with one bounded retry, and the
merging of a mixed question's two answers.

Each agent *prefers* its own Knowledge Base Categories; the retriever still adds the best
chunks from elsewhere (D-21), and grounding, Citation validation and Answer Coverage are the
answer engine's, unchanged. The first search uses the classifier's standalone question (the
Employee's own words and topics); when it finds no usable evidence at all, the agent searches
once more with its own domain-specific wording, and keeps that result only if it is an actual
answer, never a clarifying question about topics the Employee didn't raise.
"""

from collections.abc import Callable, Sequence
from dataclasses import replace

from smartdesk.answering import presentation
from smartdesk.answering.engine import KNOWLEDGE_BASE_TASK, AnswerEngine, AnswerTask
from smartdesk.answering.models import AnswerStatus, GroundedAnswer
from smartdesk.conversation import Turn
from smartdesk.routing.responders import TurnContext

Progress = Callable[[str], None] | None


def scoped(conversation: Sequence[Turn], question: str) -> list[Turn]:
    """The conversation with its latest Employee message replaced by `question`: one domain's
    part of a mixed question, answered on its own."""
    return [*conversation[:-1], Turn(role="employee", content=question)]


def as_question(context: TurnContext) -> TurnContext:
    """The context with the intent set to a Knowledge Base question, so an answer that falls
    short gets the usual Escalation Offer (an IT problem report the agent answers first)."""
    classification = context.classification.model_copy(update={"intent": "knowledge_base_question"})
    return replace(context, classification=classification)


def answer_in_domain(
    answers: AnswerEngine,
    conversation: Sequence[Turn],
    query: str,
    prefer: Sequence[str],
    *,
    alternative: str = "",
    task: AnswerTask = KNOWLEDGE_BASE_TASK,
) -> GroundedAnswer:
    """Answer from the agent's preferred Categories; one retry with the alternative wording
    only when nothing relevant was found (no model call was spent on the first attempt), kept
    only if it answers at least part of the question."""
    first = answers.answer(conversation, query, task, prefer=prefer)
    retry = alternative.strip()
    if first.outcome != "no_evidence" or not retry or retry.lower() == query.strip().lower():
        return first
    second = answers.answer(conversation, retry, task, prefer=prefer)
    return second if second.coverage in ("answered", "partially_answered") else first


_RANK: dict[AnswerStatus | None, int] = {"answered": 2, "partially_answered": 1}


def merged_coverage(statuses: Sequence[AnswerStatus | None]) -> AnswerStatus:
    """Answer Coverage of a mixed question: answered only when every part is answered,
    unanswered only when no part is, partially answered otherwise."""
    ranks = [_RANK.get(s, 0) for s in statuses]
    if all(r == 2 for r in ranks):
        return "answered"
    if all(r == 0 for r in ranks):
        return "unanswered"
    return "partially_answered"


def merge(parts: Sequence[tuple[str, GroundedAnswer]]) -> GroundedAnswer:
    """One answer from each domain's (question, answer): the texts in order, every Citation
    once, and each unanswered part named in the Employee's own words."""
    paragraphs: list[str] = []
    unresolved: list[str] = []
    for question, answer in parts:
        if answer.coverage in ("answered", "partially_answered"):
            paragraphs.append(answer.text)
            unresolved.extend(answer.unresolved_parts)
        else:  # unanswered, unreliable or a clarification: say which part it was
            paragraphs.append(presentation.gap_sentence("unanswered", question))
            unresolved.append(question)
    answered_parts = [a for _, a in parts if a.coverage in ("answered", "partially_answered")]
    return GroundedAnswer(
        "\n\n".join(paragraphs),
        merged_coverage([a.coverage for _, a in parts]),
        "answered" if answered_parts else "no_evidence",
        tuple(dict.fromkeys(c for a in answered_parts for c in a.citations)),
        tuple(dict.fromkeys(i for _, a in parts for i in a.retrieved_chunk_ids)),
        tuple(dict.fromkeys(i for a in answered_parts for i in a.cited_chunk_ids)),
        tuple(dict.fromkeys(unresolved)),
    )
