"""Answer Coverage, computed by code from component statuses (ADR-0003, AC-A4).

The model reports a status per question part; it can never set the overall coverage.
"""

from collections.abc import Sequence

from smartdesk.answering.models import AnswerStatus


def compute_coverage(statuses: Sequence[AnswerStatus]) -> AnswerStatus:
    if statuses and all(s == "answered" for s in statuses):
        return "answered"
    if any(s != "unanswered" for s in statuses):
        return "partially_answered"
    return "unanswered"
