"""Fake LLM providers for tests and for running the skeleton without credentials."""

from collections.abc import Iterable, Sequence

from smartdesk.llm.provider import Turn


class ScriptedLLM:
    """Returns pre-scripted replies in order and records every conversation it was given."""

    def __init__(self, replies: Iterable[str]) -> None:
        self._replies = list(replies)
        self.calls: list[list[Turn]] = []

    def reply(self, conversation: Sequence[Turn]) -> str:
        self.calls.append(list(conversation))
        if not self._replies:
            raise AssertionError("ScriptedLLM ran out of scripted replies")
        return self._replies.pop(0)


class OfflineLLM:
    """Deterministic placeholder used when no real model is configured (development only)."""

    def reply(self, conversation: Sequence[Turn]) -> str:
        return (
            "SmartDesk is running in offline development mode, so no AI model is connected yet. "
            f"This conversation has {len(conversation)} message(s) so far."
        )
