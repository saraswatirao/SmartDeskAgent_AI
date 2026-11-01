"""Typed configuration from environment variables (D-12, D-17).

Startup validation reports problems by setting *name* only, never by value, so secrets can't
leak into terminals or logs.
"""

from typing import Literal

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProviderName = Literal["offline"]  # "openai" is added by ticket 05


class Settings(BaseSettings):
    """All SmartDesk settings. Each field reads the environment variable named in its alias."""

    model_config = SettingsConfigDict(
        extra="ignore",
        populate_by_name=True,
        env_file_encoding="utf-8",
    )

    llm_provider: LLMProviderName = Field(validation_alias="SMARTDESK_LLM_PROVIDER")
    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    log_level: str = Field(default="INFO", validation_alias="SMARTDESK_LOG_LEVEL")


class ConfigurationError(Exception):
    """Raised at startup when required settings are missing or invalid."""

    def __init__(self, missing: list[str], invalid: list[str]) -> None:
        self.missing = missing
        self.invalid = invalid
        parts = []
        if missing:
            parts.append("missing required settings: " + ", ".join(missing))
        if invalid:
            parts.append("invalid settings: " + ", ".join(invalid))
        super().__init__(
            "SmartDesk configuration error: "
            + "; ".join(parts)
            + ". See .env.example for every setting."
        )


def load_settings(env_file: str | None = ".env") -> Settings:
    """Load and validate settings from the environment and, optionally, a .env file."""
    try:
        return Settings(_env_file=env_file)  # type: ignore[call-arg]
    except ValidationError as exc:
        missing: list[str] = []
        invalid: list[str] = []
        for error in exc.errors(include_input=False, include_url=False):
            name = str(error["loc"][0]) if error["loc"] else "unknown"
            (missing if error["type"] == "missing" else invalid).append(name)
        raise ConfigurationError(missing=missing, invalid=invalid) from None
