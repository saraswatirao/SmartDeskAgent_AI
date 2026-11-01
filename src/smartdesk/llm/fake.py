"""Fake LLM providers for tests and for running the skeleton without credentials."""

from collections.abc import Iterable, Sequence

from pydantic import BaseModel

from smartdesk.llm.errors import LLMUnavailableError
from smartdesk.llm.provider import Turn

ScriptedOutput = str | BaseModel | dict[str, object]


class ScriptedLLM:
    """Returns pre-scripted outputs in order and records every conversation it was given.

    Scripted items are returned by `reply` as text, or validated against the requested schema
    by `structured` (a dict or a model instance).
    """

    def __init__(self, outputs: Iterable[ScriptedOutput]) -> None:
        self._outputs = list(outputs)
        self.calls: list[list[Turn]] = []

    def _next(self, conversation: Sequence[Turn]) -> ScriptedOutput:
        self.calls.append(list(conversation))
        if not self._outputs:
            raise AssertionError("ScriptedLLM ran out of scripted outputs")
        return self._outputs.pop(0)

    def reply(self, conversation: Sequence[Turn]) -> str:
        return str(self._next(conversation))

    def structured[T: BaseModel](
        self, conversation: Sequence[Turn], schema: type[T], instructions: str
    ) -> T:
        output = self._next(conversation)
        return schema.model_validate(
            output.model_dump() if isinstance(output, BaseModel) else output
        )


class OfflineLLM:
    """Deterministic placeholder used when no real model is configured (development only)."""

    def reply(self, conversation: Sequence[Turn]) -> str:
        return (
            "SmartDesk is running in offline development mode, so no AI model is connected yet. "
            f"This conversation has {len(conversation)} message(s) so far."
        )

    def structured[T: BaseModel](
        self, conversation: Sequence[Turn], schema: type[T], instructions: str
    ) -> T:
        raise LLMUnavailableError("offline_mode")
