"""Deterministic Citation validation (ADR-0003, AC-A3).

- Any reference to a passage that wasn't retrieved this turn (in a component, or in the
  clarification options when a clarification is requested) invalidates the whole answer: an
  invented reference means the model can't be trusted for that turn (returns `None`).
- A component claiming to be (partially) answered without any passage reference, or with an
  empty answer, is unsupported and becomes unanswered.
- Passage references on an unanswered component are dropped.

A valid reference does not prove a claim is supported by the passage; that limit is known and
documented in ADR-0003.
"""

from collections.abc import Set

from smartdesk.answering.models import AnswerComponent, StructuredAnswer


def validate_answer(
    structured: StructuredAnswer, retrieved_labels: Set[str]
) -> list[AnswerComponent] | None:
    """Return the validated components, or `None` if the answer must not be shown at all."""
    referenced = {label for c in structured.components for label in c.passage_labels}
    if structured.needs_clarification:
        referenced |= set(structured.clarification_labels)
    if not referenced <= retrieved_labels:
        return None

    components: list[AnswerComponent] = []
    for component in structured.components:
        labels = list(dict.fromkeys(component.passage_labels))  # de-duplicate, keep order
        supported = component.status != "unanswered" and labels and component.answer.strip()
        if supported:
            components.append(component.model_copy(update={"passage_labels": labels}))
        else:
            components.append(
                component.model_copy(update={"status": "unanswered", "passage_labels": []})
            )
    return components
