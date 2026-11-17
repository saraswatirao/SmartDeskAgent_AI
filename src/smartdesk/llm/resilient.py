"""Provider-independent resilience policy for model calls (D-12, D-19).

- Transient failures: bounded retries with exponential backoff, then the next chat model in the
  chain (the optional fallback), then a clear `LLMUnavailableError`.
- Malformed structured output: retried once on the same model, then reported as a failure; it is
  never returned.
- Authentication and rejected requests: no retries, no fallback.
- A requested temperature the model doesn't accept: logged, remembered for that model, and the
  call is repeated once without it, so an optional setting never fails a request.
- Embeddings never switch models, because vectors from different models aren't comparable.
- Token usage is logged for every attempt that reports it; conversation content is never logged.
"""

import time
from collections.abc import Callable, Sequence
from typing import Literal

from pydantic import BaseModel

from smartdesk.conversation import Turn
from smartdesk.llm.errors import (
    AuthenticationModelError,
    LLMUnavailableError,
    MalformedOutputError,
    ModelNotAvailableError,
    PermanentModelError,
    TokenUsage,
    TransientModelError,
    UnavailableReason,
    UnsupportedTemperatureError,
)
from smartdesk.llm.provider import ModelCall, ModelClient
from smartdesk.observability import tracing
from smartdesk.observability.logging import log_event

Operation = Literal["text", "structured", "embed"]


def _tokens(usage: TokenUsage) -> dict[str, int]:
    return {"input": usage.input_tokens, "output": usage.output_tokens}


class ResilientLLM:
    """Implements `LLMProvider` and `EmbeddingProvider` on top of a `ModelClient`."""

    def __init__(
        self,
        client: ModelClient,
        *,
        chat_models: Sequence[str],
        embedding_model: str,
        reply_instructions: str,
        max_retries: int = 2,
        backoff_seconds: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not chat_models:
            raise ValueError("at least one chat model is required")
        self._client = client
        self._chat_models = list(chat_models)
        self._embedding_model = embedding_model
        self._reply_instructions = reply_instructions
        self._max_retries = max_retries
        self._backoff_seconds = backoff_seconds
        self._sleep = sleep
        self._no_temperature: set[str] = set()  # models that rejected a requested temperature

    def reply(self, conversation: Sequence[Turn]) -> str:
        return self._run(
            "text",
            self._chat_models,
            lambda model: self._client.complete_text(model, conversation, self._reply_instructions),
        )

    def structured[T: BaseModel](
        self,
        conversation: Sequence[Turn],
        schema: type[T],
        instructions: str,
        *,
        temperature: float | None = None,
    ) -> T:
        return self._run(
            "structured",
            self._chat_models,
            lambda model: self._client.complete_structured(
                model,
                conversation,
                instructions,
                schema,
                temperature=None if model in self._no_temperature else temperature,
            ),
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return self._run(
            "embed",
            [self._embedding_model],
            lambda model: self._client.embed(model, texts),
        )

    def _run[T](
        self, operation: Operation, models: Sequence[str], call: Callable[[str], ModelCall[T]]
    ) -> T:
        # The span carries the model and token counts only, never the conversation.
        run_type = "embedding" if operation == "embed" else "llm"
        with tracing.span(f"llm.{operation}", run_type, inputs={"operation": operation}):
            return self._attempts(operation, models, call)

    def _attempts[T](
        self, operation: Operation, models: Sequence[str], call: Callable[[str], ModelCall[T]]
    ) -> T:
        reason: UnavailableReason = "transient_failures_exhausted"
        for model in models:
            component = f"llm:{operation}:{model}"
            retries = 0
            malformed = 0
            while True:
                started = time.perf_counter()
                try:
                    result = call(model)
                except TransientModelError:
                    log_event(
                        "llm_error",
                        component=component,
                        error_type="transient",
                        retry_count=retries,
                    )
                    if retries >= self._max_retries:
                        reason = "transient_failures_exhausted"
                        break  # try the next model, if any
                    self._sleep(self._backoff_seconds * 2**retries)
                    retries += 1
                    continue
                except MalformedOutputError as exc:
                    malformed += 1
                    log_event(
                        "llm_error",
                        component=component,
                        error_type="malformed_output",
                        retry_count=malformed,
                        tokens=_tokens(exc.usage) if exc.usage else None,
                    )
                    if malformed > 1:
                        raise LLMUnavailableError("malformed_output") from None
                    continue
                except UnsupportedTemperatureError:
                    log_event(
                        "llm_error", component=component, error_type="temperature_unsupported"
                    )
                    self._no_temperature.add(model)
                    continue
                except AuthenticationModelError:
                    log_event("llm_error", component=component, error_type="authentication")
                    raise LLMUnavailableError("authentication_failed") from None
                except ModelNotAvailableError:
                    log_event("llm_error", component=component, error_type="model_not_available")
                    reason = "model_not_available"
                    break  # try the next model, if any
                except PermanentModelError:
                    log_event("llm_error", component=component, error_type="request_rejected")
                    raise LLMUnavailableError("request_rejected") from None
                log_event(
                    "llm_call",
                    component=component,
                    tokens=_tokens(result.usage),
                    latency_ms=round((time.perf_counter() - started) * 1000, 1),
                    retry_count=retries,
                )
                tracing.record_model_call(
                    model,
                    result.usage.input_tokens,
                    result.usage.output_tokens,
                    retries,
                    "embedding" if operation == "embed" else "chat",
                )
                return result.value
        raise LLMUnavailableError(reason)
