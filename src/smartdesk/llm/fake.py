"""Fake LLM providers for tests and for running the skeleton without credentials."""

import hashlib
import math
import re
from collections.abc import Iterable, Mapping, Sequence

from pydantic import BaseModel

from smartdesk.conversation import Turn
from smartdesk.llm.errors import LLMUnavailableError

ScriptedOutput = str | BaseModel | Mapping[str, object]


class ScriptedLLM:
    """Returns pre-scripted outputs in order and records every conversation it was given.

    Scripted items are returned by `reply` as text, or validated against the requested schema
    by `structured` (a dict or a model instance).
    """

    def __init__(self, outputs: Iterable[ScriptedOutput]) -> None:
        self._outputs = list(outputs)
        self.calls: list[list[Turn]] = []
        self.instructions: list[str] = []  # per call; "" for free-text replies
        self.temperatures: list[float | None] = []  # per structured call

    def _next(self, conversation: Sequence[Turn], instructions: str = "") -> ScriptedOutput:
        self.calls.append(list(conversation))
        self.instructions.append(instructions)
        if not self._outputs:
            raise AssertionError("ScriptedLLM ran out of scripted outputs")
        return self._outputs.pop(0)

    def reply(self, conversation: Sequence[Turn]) -> str:
        return str(self._next(conversation))

    def structured[T: BaseModel](
        self,
        conversation: Sequence[Turn],
        schema: type[T],
        instructions: str,
        *,
        temperature: float | None = None,
    ) -> T:
        self.temperatures.append(temperature)
        output = self._next(conversation, instructions)
        return schema.model_validate(
            output.model_dump() if isinstance(output, BaseModel) else output
        )


class HashingEmbedder:
    """Deterministic bag-of-words embeddings via feature hashing, for tests and offline use.

    Texts sharing words get similar vectors, so retrieval behaves sensibly without any API.
    Not a substitute for real embeddings in evaluation or the graded demo.
    """

    dimension = 256

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.md5(word.encode("utf-8"), usedforsecurity=False).digest()
            index = int.from_bytes(digest[:4], "little") % self.dimension
            vector[index] += 1.0 if digest[4] % 2 else -1.0
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0:
            vector[0], norm = 1.0, 1.0
        return [v / norm for v in vector]


class OfflineLLM:
    """Deterministic placeholder used when no real model is configured (development only)."""

    def reply(self, conversation: Sequence[Turn]) -> str:
        return (
            "SmartDesk is running in offline development mode, so no AI model is connected yet. "
            f"This conversation has {len(conversation)} message(s) so far."
        )

    def structured[T: BaseModel](
        self,
        conversation: Sequence[Turn],
        schema: type[T],
        instructions: str,
        *,
        temperature: float | None = None,
    ) -> T:
        raise LLMUnavailableError("offline_mode")
