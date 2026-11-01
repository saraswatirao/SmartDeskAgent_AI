"""The OpenAI adapter against simulated HTTP responses (ticket 05). No network, no real key."""

import json
from typing import Any

import httpx2
import pytest
from pydantic import BaseModel

from smartdesk.conversation import Turn
from smartdesk.llm.errors import (
    AuthenticationModelError,
    MalformedOutputError,
    ModelNotAvailableError,
    PermanentModelError,
    TransientModelError,
)
from smartdesk.llm.openai_client import OpenAIModelClient
from smartdesk.llm.resilient import ResilientLLM

CONVERSATION = [Turn(role="employee", content="Hello")]


class Answer(BaseModel):
    text: str


def client_returning(status: int, body: dict[str, Any]) -> OpenAIModelClient:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json=body)

    return OpenAIModelClient(
        api_key="test-key-not-real",
        timeout_seconds=7.0,
        transport=httpx2.MockTransport(handler),
    )


def chat_body(content: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {"prompt_tokens": 20, "completion_tokens": 4, "total_tokens": 24},
    }


def test_the_configured_timeout_is_sent_with_every_request() -> None:
    seen: list[dict[str, float]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.extensions["timeout"])
        return httpx2.Response(200, json=chat_body("hi"))

    client = OpenAIModelClient(
        api_key="test-key-not-real", timeout_seconds=7.0, transport=httpx2.MockTransport(handler)
    )
    client.complete_text("test-model", CONVERSATION, "Be brief.")

    assert seen and seen[0]["read"] == 7.0


def test_timeouts_go_through_our_retry_policy_then_the_fallback() -> None:
    requested_models: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        model = json.loads(request.content)["model"]
        requested_models.append(model)
        if model == "primary-model":
            raise httpx2.ReadTimeout("timed out", request=request)
        return httpx2.Response(200, json=chat_body("from fallback"))

    client = OpenAIModelClient(
        api_key="test-key-not-real", timeout_seconds=1.0, transport=httpx2.MockTransport(handler)
    )
    llm = ResilientLLM(
        client,
        chat_models=["primary-model", "fallback-model"],
        embedding_model="embed-model",
        reply_instructions="Be brief.",
        max_retries=1,
        sleep=lambda _: None,
    )

    assert llm.reply(CONVERSATION) == "from fallback"
    # Exactly one request per policy attempt: the SDK's own retries are disabled.
    assert requested_models == ["primary-model", "primary-model", "fallback-model"]


def test_text_completion_returns_text_and_usage() -> None:
    call = client_returning(200, chat_body("Hi there")).complete_text(
        "test-model", CONVERSATION, "Be brief."
    )

    assert call.value == "Hi there"
    assert (call.usage.input_tokens, call.usage.output_tokens) == (20, 4)


def test_structured_completion_is_validated_against_the_schema() -> None:
    call = client_returning(200, chat_body(json.dumps({"text": "valid"}))).complete_structured(
        "test-model", CONVERSATION, "Be brief.", Answer
    )

    assert call.value == Answer(text="valid")


def test_structured_completion_that_does_not_match_the_schema_is_malformed() -> None:
    client = client_returning(200, chat_body(json.dumps({"wrong": 1})))

    with pytest.raises(MalformedOutputError):
        client.complete_structured("test-model", CONVERSATION, "Be brief.", Answer)


def test_embeddings_return_one_vector_per_input() -> None:
    body = {
        "object": "list",
        "model": "embed-model",
        "data": [
            {"object": "embedding", "index": 0, "embedding": [0.1, 0.2]},
            {"object": "embedding", "index": 1, "embedding": [0.3, 0.4]},
        ],
        "usage": {"prompt_tokens": 6, "total_tokens": 6},
    }
    call = client_returning(200, body).embed("embed-model", ["a", "b"])

    assert call.value == [[0.1, 0.2], [0.3, 0.4]]
    assert call.usage.input_tokens == 6


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (
            429,
            {"error": {"message": "slow down", "code": "rate_limit_exceeded"}},
            TransientModelError,
        ),
        (500, {"error": {"message": "boom"}}, TransientModelError),
        (503, {"error": {"message": "overloaded"}}, TransientModelError),
        (
            401,
            {"error": {"message": "bad key", "code": "invalid_api_key"}},
            AuthenticationModelError,
        ),
        (403, {"error": {"message": "forbidden"}}, AuthenticationModelError),
        (
            404,
            {"error": {"message": "no such model", "code": "model_not_found"}},
            ModelNotAvailableError,
        ),
        (429, {"error": {"message": "quota", "code": "insufficient_quota"}}, PermanentModelError),
        (400, {"error": {"message": "bad request"}}, PermanentModelError),
    ],
)
def test_provider_errors_are_classified(status: int, body: dict[str, Any], expected: type) -> None:
    client = client_returning(status, body)

    with pytest.raises(expected):
        client.complete_text("test-model", CONVERSATION, "Be brief.")


def test_timeouts_are_transient() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("timed out", request=request)

    client = OpenAIModelClient(
        api_key="test-key-not-real", timeout_seconds=1.0, transport=httpx2.MockTransport(handler)
    )

    with pytest.raises(TransientModelError):
        client.complete_text("test-model", CONVERSATION, "Be brief.")


def test_error_messages_never_contain_the_api_key() -> None:
    client = client_returning(401, {"error": {"message": "bad key", "code": "invalid_api_key"}})

    with pytest.raises(AuthenticationModelError) as excinfo:
        client.complete_text("test-model", CONVERSATION, "Be brief.")
    assert "test-key-not-real" not in str(excinfo.value)
