"""OpenAI adapter: one attempt per call, provider errors translated into SmartDesk's classes.

Retries, fallback and backoff are *not* done here; they belong to `ResilientLLM`. The SDK's own
retries are therefore disabled, and every request has an explicit timeout (D-12, D-19).
"""

import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

import httpx2
import openai
import pydantic
from openai.types import CompletionUsage
from openai.types.create_embedding_response import Usage as EmbeddingUsage
from pydantic import BaseModel

from smartdesk.conversation import Turn
from smartdesk.llm.errors import (
    AuthenticationModelError,
    MalformedOutputError,
    ModelNotAvailableError,
    PermanentModelError,
    TokenUsage,
    TransientModelError,
    UnsupportedTemperatureError,
)
from smartdesk.llm.provider import ModelCall


def _usage(usage: CompletionUsage | EmbeddingUsage | None) -> TokenUsage:
    if usage is None:
        return TokenUsage(input_tokens=0)
    output = usage.completion_tokens if isinstance(usage, CompletionUsage) else 0
    return TokenUsage(input_tokens=usage.prompt_tokens or 0, output_tokens=output or 0)


@contextmanager
def _translated_errors() -> Iterator[None]:
    """Map OpenAI SDK exceptions to SmartDesk model errors, without echoing provider text."""
    try:
        yield
    except (openai.APITimeoutError, openai.APIConnectionError):
        raise TransientModelError("request timed out or could not connect") from None
    except openai.RateLimitError as exc:
        if exc.code == "insufficient_quota":
            raise PermanentModelError("account has insufficient quota") from None
        raise TransientModelError("rate limited") from None
    except (openai.AuthenticationError, openai.PermissionDeniedError) as exc:
        raise AuthenticationModelError(
            f"provider rejected credentials ({exc.status_code})"
        ) from None
    except openai.NotFoundError:
        raise ModelNotAvailableError("model not found or not available") from None
    except openai.APIStatusError as exc:
        if exc.status_code >= 500:
            raise TransientModelError(f"provider server error ({exc.status_code})") from None
        if exc.code == "model_not_found":
            raise ModelNotAvailableError("model not found or not available") from None
        if exc.status_code == 400 and getattr(exc, "param", None) == "temperature":
            raise UnsupportedTemperatureError("model rejected the temperature") from None
        raise PermanentModelError(f"provider rejected the request ({exc.status_code})") from None
    except openai.LengthFinishReasonError as exc:
        raise MalformedOutputError(
            "output was cut off before it was complete", usage=_usage(exc.completion.usage)
        ) from None
    except (openai.ContentFilterFinishReasonError, pydantic.ValidationError, json.JSONDecodeError):
        # The SDK validated the output internally, so no usage figures are available here.
        raise MalformedOutputError("output did not match the expected structure") from None


class OpenAIModelClient:
    """Implements `ModelClient` with the OpenAI API."""

    def __init__(
        self,
        api_key: str,
        timeout_seconds: float,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        http_client = httpx2.Client(transport=transport) if transport is not None else None
        self._client = openai.OpenAI(
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=0,
            http_client=http_client,
        )

    @staticmethod
    def _messages(conversation: Sequence[Turn], instructions: str) -> list[Any]:
        messages: list[Any] = [{"role": "system", "content": instructions}]
        for turn in conversation:
            role = "user" if turn.role == "employee" else "assistant"
            messages.append({"role": role, "content": turn.content})
        return messages

    def complete_text(
        self, model: str, conversation: Sequence[Turn], instructions: str
    ) -> ModelCall[str]:
        with _translated_errors():
            response = self._client.chat.completions.create(
                model=model, messages=self._messages(conversation, instructions)
            )
        content = response.choices[0].message.content
        if not content:
            raise MalformedOutputError("empty response", usage=_usage(response.usage))
        return ModelCall(content, _usage(response.usage))

    def complete_structured[T: BaseModel](
        self,
        model: str,
        conversation: Sequence[Turn],
        instructions: str,
        schema: type[T],
        *,
        temperature: float | None = None,
    ) -> ModelCall[T]:
        # Sent only when asked for: some models reject any non-default temperature.
        options: dict[str, Any] = {} if temperature is None else {"temperature": temperature}
        with _translated_errors():
            response = self._client.chat.completions.parse(
                model=model,
                messages=self._messages(conversation, instructions),
                response_format=schema,
                **options,
            )
            message = response.choices[0].message
            if message.refusal or message.parsed is None:
                raise MalformedOutputError(
                    "model refused or returned no structured output", usage=_usage(response.usage)
                )
            value = schema.model_validate(message.parsed.model_dump())
        return ModelCall(value, _usage(response.usage))

    def embed(self, model: str, texts: Sequence[str]) -> ModelCall[list[list[float]]]:
        with _translated_errors():
            response = self._client.embeddings.create(model=model, input=list(texts))
        vectors = [item.embedding for item in sorted(response.data, key=lambda d: d.index)]
        if len(vectors) != len(texts):
            raise MalformedOutputError(
                "embedding count does not match input count", usage=_usage(response.usage)
            )
        return ModelCall(vectors, _usage(response.usage))

    def list_models(self) -> list[str]:
        """Model IDs visible to this API key (used by the on-demand model access check)."""
        with _translated_errors():
            return sorted(m.id for m in self._client.models.list())
