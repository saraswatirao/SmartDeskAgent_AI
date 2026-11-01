"""The LLM Provider interface (D-19).

Application logic depends only on this interface. Provider-specific adapters (OpenAI in
ticket 05) and the test fakes implement it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

Role = Literal["employee", "assistant"]


@dataclass(frozen=True)
class Turn:
    """One message in a conversation."""

    role: Role
    content: str


class LLMProvider(Protocol):
    """Produces SmartDesk's next reply for a conversation."""

    def reply(self, conversation: Sequence[Turn]) -> str:
        """Return the assistant's reply to the conversation so far."""
        ...
