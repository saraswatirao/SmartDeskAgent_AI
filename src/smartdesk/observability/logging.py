"""Privacy-safe structured event logging (D-11, D-16).

Only allow-listed fields are ever written, so conversation text, Ticket descriptions,
Sensitive Disclosures and secrets cannot reach the logs by accident. String values are also
scrubbed of email addresses as a second line of defence.
"""

import json
import logging
import re
from typing import Any

LOGGER_NAME = "smartdesk"

ALLOWED_FIELDS = frozenset(
    {
        "session_id",
        "request_id",
        "component",
        "intent",
        "answer_coverage",
        "passage_ids",  # retrieved Chunk IDs
        "cited_passage_ids",
        "outcome",
        "escalation_offer",  # the offer's reason only, never the question text
        "latency_ms",
        "tokens",
        "error_type",
        "retry_count",
        "ticket_action",
        "smartdesk_reference",
        "agent",  # which specialist handled the turn: a fixed label, never content
        "answer_path",  # how an answer or clarification came about: a fixed label, never content
    }
)

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

_logger = logging.getLogger(LOGGER_NAME)


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return _EMAIL.sub("[email]", value)
    if isinstance(value, list | tuple):
        return [_scrub(v) for v in value]
    return value


def log_event(event: str, **fields: Any) -> None:
    """Write one structured log record containing only allow-listed fields."""
    record: dict[str, Any] = {"event": _scrub(event)}
    dropped = 0
    for key, value in fields.items():
        if key in ALLOWED_FIELDS:
            record[key] = _scrub(value)
        else:
            dropped += 1
    if dropped:
        record["dropped_fields"] = dropped
    _logger.info(json.dumps(record, default=str))
