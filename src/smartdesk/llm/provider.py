"""LLM interfaces (D-19).

Two seams live here:

- `LLMProvider` / `EmbeddingProvider`: what application logic depends on.
- `ModelClient`: one provider's low-level, single-attempt operations, implemented by adapters
  (OpenAI) and wrapped by the resilience policy. Keeping it here means the adapter and the
  policy depend on this module, not on each other.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel

from smartdesk.llm.errors import TokenUsage

Role = Literal["employee", "assistant"]


@dataclass(frozen=True)
class Turn:
    """One message in a conversation."""

    role: Role
    content: str


class LLMProvider(Protocol):
    """Chat model operations used by SmartDesk."""

    def reply(self, conversation: Sequence[Turn]) -> str:
        """Return the assistant's free-text reply to the conversation so far."""
        ...

    def structured[T: BaseModel](
        self, conversation: Sequence[Turn], schema: type[T], instructions: str
    ) -> T:
        """Return output validated against `schema`; never returns unvalidated output."""
        ...


class EmbeddingProvider(Protocol):
    """Embedding operations used by retrieval."""

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one embedding vector per input text, in order."""
        ...


@dataclass(frozen=True)
class ModelCall[T]:
    """The result of one low-level model call."""

    value: T
    usage: TokenUsage


class ModelClient(Protocol):
    """One provider's low-level operations: a single attempt each, errors already classified."""

    def complete_text(
        self, model: str, conversation: Sequence[Turn], instructions: str
    ) -> ModelCall[str]: ...

    def complete_structured[T: BaseModel](
        self, model: str, conversation: Sequence[Turn], instructions: str, schema: type[T]
    ) -> ModelCall[T]: ...

    def embed(self, model: str, texts: Sequence[str]) -> ModelCall[list[list[float]]]: ...
