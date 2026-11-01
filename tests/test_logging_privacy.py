"""Logs never contain raw Employee emails or conversation content (AC-K2 privacy rules)."""

import json
import logging

import pytest

from smartdesk.app.service import ApplicationService
from smartdesk.llm.fake import ScriptedLLM
from smartdesk.observability.logging import LOGGER_NAME, log_event


def _records(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == LOGGER_NAME]


def test_conversation_text_and_emails_never_reach_the_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    service = ApplicationService(llm=ScriptedLLM(["Thanks, jane.doe@novatech.example!"]))
    session_id = service.start_session()

    service.send_message(session_id, "My email is jane.doe@novatech.example and my VPN is broken")

    output = "\n".join(_records(caplog))
    assert output, "expected structured log records"
    assert "jane.doe@novatech.example" not in output
    assert "VPN is broken" not in output
    assert "turn_completed" in output


def test_fields_outside_the_allow_list_are_dropped(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    log_event(
        "example",
        session_id="abc123",
        description="Laptop stolen from my car",
        error_type="timeout for jane.doe@novatech.example",
    )

    record = json.loads(_records(caplog)[-1])
    assert record["session_id"] == "abc123"
    assert "description" not in record
    assert record["dropped_fields"] == 1
    assert record["error_type"] == "timeout for [email]"
