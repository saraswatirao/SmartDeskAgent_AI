"""Provider-independent model errors (D-12, D-19).

Low-level adapters translate provider-specific exceptions into these classes; the resilience
policy decides what to do with each. Messages never include credentials or conversation text.
"""

from dataclasses import dataclass
from typing import Literal

UnavailableReason = Literal[
    "transient_failures_exhausted",
    "malformed_output",
    "authentication_failed",
    "model_not_available",
    "request_rejected",
    "offline_mode",
]


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int
    output_tokens: int = 0


class ModelError(Exception):
    """Base class for errors raised by a low-level model client."""


class TransientModelError(ModelError):
    """Temporary failure worth retrying: timeout, connection error, rate limit, server error."""


class UnsupportedTemperatureError(ModelError):
    """The model doesn't accept the requested temperature. The request itself is fine."""


class PermanentModelError(ModelError):
    """The request will not succeed if repeated unchanged (e.g. rejected request, no quota)."""


class AuthenticationModelError(PermanentModelError):
    """Credentials are missing, invalid or not allowed to use the model."""


class ModelNotAvailableError(PermanentModelError):
    """The requested model does not exist or is not available to this account."""


class MalformedOutputError(ModelError):
    """The model's output did not match the requested structure.

    `usage` carries the tokens the failed attempt consumed, when the provider reported them.
    """

    def __init__(self, message: str, usage: TokenUsage | None = None) -> None:
        super().__init__(message)
        self.usage = usage


class LLMUnavailableError(Exception):
    """Raised to the application when no valid model output could be obtained."""

    def __init__(self, reason: UnavailableReason) -> None:
        self.reason: UnavailableReason = reason
        super().__init__(f"The AI model is unavailable ({reason}).")
