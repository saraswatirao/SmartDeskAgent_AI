"""Retry, fallback and structured-output behaviour at the LLM Provider seam (ticket 05, D-12, D-19).

A fake low-level model client simulates provider outcomes; no real credentials are used.
"""

import json
import logging
from collections.abc import Sequence
from typing import Any

import pytest
from pydantic import BaseModel

from smartdesk.conversation import Turn
from smartdesk.llm.errors import (
    AuthenticationModelError,
    LLMUnavailableError,
    MalformedOutputError,
    ModelNotAvailableError,
    TokenUsage,
    TransientModelError,
)
from smartdesk.llm.provider import ModelCall
from smartdesk.llm.resilient import ResilientLLM
from smartdesk.observability.logging import LOGGER_NAME

USAGE = TokenUsage(input_tokens=12, output_tokens=5)


class Answer(BaseModel):
    text: str


class FakeModelClient:
    """Plays back scripted outcomes; an Exception instance is raised, anything else is returned."""

    def __init__(self, outcomes: Sequence[Any]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[tuple[str, str]] = []  # (operation, model)

    def _next(self, operation: str, model: str) -> Any:
        self.calls.append((operation, model))
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def complete_text(
        self, model: str, conversation: Sequence[Turn], instructions: str
    ) -> ModelCall[str]:
        return ModelCall(self._next("text", model), USAGE)

    def complete_structured[T: BaseModel](
        self,
        model: str,
        conversation: Sequence[Turn],
        instructions: str,
        schema: type[T],
        *,
        temperature: float | None = None,
    ) -> ModelCall[T]:
        return ModelCall(schema.model_validate(self._next("structured", model)), USAGE)

    def embed(self, model: str, texts: Sequence[str]) -> ModelCall[list[list[float]]]:
        return ModelCall(self._next("embed", model), USAGE)


def make_llm(
    client: FakeModelClient, *, fallback: str | None = None
) -> tuple[ResilientLLM, list[float]]:
    sleeps: list[float] = []
    llm = ResilientLLM(
        client,
        chat_models=["chat-primary"] + ([fallback] if fallback else []),
        embedding_model="embed-model",
        reply_instructions="Be brief.",
        max_retries=2,
        backoff_seconds=0.5,
        sleep=sleeps.append,
    )
    return llm, sleeps


CONVERSATION = [Turn(role="employee", content="How do I reset my password?")]


def test_transient_failure_is_retried_with_exponential_backoff() -> None:
    client = FakeModelClient([TransientModelError("timeout"), TransientModelError("429"), "Hi!"])
    llm, sleeps = make_llm(client)

    assert llm.reply(CONVERSATION) == "Hi!"
    assert sleeps == [0.5, 1.0]
    assert [m for _, m in client.calls] == ["chat-primary"] * 3


def test_fallback_model_is_used_after_retries_are_exhausted() -> None:
    client = FakeModelClient([TransientModelError("x")] * 3 + ["from fallback"])
    llm, _ = make_llm(client, fallback="chat-fallback")

    assert llm.reply(CONVERSATION) == "from fallback"
    assert [m for _, m in client.calls] == ["chat-primary"] * 3 + ["chat-fallback"]


def test_without_a_fallback_exhausted_retries_fail_clearly() -> None:
    client = FakeModelClient([TransientModelError("x")] * 3)
    llm, _ = make_llm(client)

    with pytest.raises(LLMUnavailableError) as excinfo:
        llm.reply(CONVERSATION)
    assert excinfo.value.reason == "transient_failures_exhausted"


def test_authentication_failure_is_not_retried_and_skips_the_fallback() -> None:
    client = FakeModelClient([AuthenticationModelError("401")])
    llm, sleeps = make_llm(client, fallback="chat-fallback")

    with pytest.raises(LLMUnavailableError) as excinfo:
        llm.reply(CONVERSATION)
    assert excinfo.value.reason == "authentication_failed"
    assert len(client.calls) == 1
    assert sleeps == []


def test_unavailable_primary_model_moves_straight_to_the_fallback() -> None:
    client = FakeModelClient([ModelNotAvailableError("404"), "from fallback"])
    llm, sleeps = make_llm(client, fallback="chat-fallback")

    assert llm.reply(CONVERSATION) == "from fallback"
    assert sleeps == []


def test_malformed_structured_output_is_retried_once() -> None:
    client = FakeModelClient([MalformedOutputError("bad json"), {"text": "valid"}])
    llm, _ = make_llm(client)

    result = llm.structured(CONVERSATION, Answer, instructions="Answer briefly.")
    assert result == Answer(text="valid")


def test_repeated_malformed_output_is_reported_and_never_returned() -> None:
    client = FakeModelClient([MalformedOutputError("bad"), MalformedOutputError("bad again")])
    llm, _ = make_llm(client, fallback="chat-fallback")

    with pytest.raises(LLMUnavailableError) as excinfo:
        llm.structured(CONVERSATION, Answer, instructions="Answer briefly.")
    assert excinfo.value.reason == "malformed_output"
    assert len(client.calls) == 2


def test_embeddings_retry_but_never_switch_models() -> None:
    client = FakeModelClient([TransientModelError("x"), [[0.1, 0.2]]])
    llm, _ = make_llm(client, fallback="chat-fallback")

    assert llm.embed(["hello"]) == [[0.1, 0.2]]
    assert [m for _, m in client.calls] == ["embed-model", "embed-model"]


def test_embeddings_fail_clearly_when_retries_are_exhausted() -> None:
    client = FakeModelClient([TransientModelError("x")] * 3)
    llm, _ = make_llm(client, fallback="chat-fallback")

    with pytest.raises(LLMUnavailableError):
        llm.embed(["hello"])
    assert {m for _, m in client.calls} == {"embed-model"}


def test_token_usage_is_logged_per_call_without_conversation_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    client = FakeModelClient(["Hi!"])
    llm, _ = make_llm(client)

    llm.reply(CONVERSATION)

    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == LOGGER_NAME]
    call = next(r for r in records if r["event"] == "llm_call")
    assert call["tokens"] == {"input": 12, "output": 5}
    assert call["component"] == "llm:text:chat-primary"
    assert "reset my password" not in json.dumps(records)


def test_tokens_used_by_a_malformed_attempt_are_still_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)
    wasted = TokenUsage(input_tokens=30, output_tokens=9)
    client = FakeModelClient([MalformedOutputError("bad", usage=wasted), {"text": "valid"}])
    llm, _ = make_llm(client)

    llm.structured(CONVERSATION, Answer, instructions="Answer briefly.")

    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == LOGGER_NAME]
    failed = next(r for r in records if r.get("error_type") == "malformed_output")
    assert failed["tokens"] == {"input": 30, "output": 9}
