"""Typed configuration from environment variables (D-05, D-12, D-17, D-19).

Startup validation reports problems by setting *name* only, never by value, so secrets can't
leak into terminals or logs. Model IDs are always configured, never hard-coded.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProviderName = Literal["offline", "openai"]
# "jira" creates real Tickets; "mock" is the labelled in-memory mode. Never switched silently.
TicketingProviderName = Literal["jira", "mock"]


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


@dataclass(frozen=True)
class OpenAISettings:
    """The OpenAI settings, guaranteed complete."""

    api_key: SecretStr
    chat_models: tuple[str, ...]  # primary first, then the optional fallback
    embedding_model: str
    timeout_seconds: float
    max_retries: int
    backoff_seconds: float


@dataclass(frozen=True)
class JiraSettings:
    """The Jira Cloud settings, guaranteed complete (ADR-0001)."""

    base_url: str  # https://<site>.atlassian.net, without a trailing slash
    email: str = field(repr=False)  # the Atlassian account that owns the API token
    api_token: SecretStr
    project_key: str
    timeout_seconds: float


class Settings(BaseSettings):
    """All SmartDesk settings. Each field reads the environment variable named in its alias."""

    model_config = SettingsConfigDict(
        extra="ignore",
        populate_by_name=True,
        env_file_encoding="utf-8",
    )

    llm_provider: LLMProviderName = Field(validation_alias="SMARTDESK_LLM_PROVIDER")
    auth_db_path: Path = Field(
        default=Path("var/auth/users.sqlite3"), validation_alias="SMARTDESK_AUTH_DB_PATH"
    )
    conversation_db_path: Path = Field(
        default=Path("var/conversations/history.sqlite3"),
        validation_alias="SMARTDESK_CONVERSATION_DB_PATH",
    )
    feedback_db_path: Path = Field(
        default=Path("var/feedback/feedback.sqlite3"), validation_alias="SMARTDESK_FEEDBACK_DB_PATH"
    )
    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    chat_model: str | None = Field(default=None, validation_alias="SMARTDESK_CHAT_MODEL")
    fallback_model: str | None = Field(default=None, validation_alias="SMARTDESK_FALLBACK_MODEL")
    embedding_model: str | None = Field(default=None, validation_alias="SMARTDESK_EMBEDDING_MODEL")
    llm_timeout_seconds: float = Field(
        default=30.0, gt=0, le=300, validation_alias="SMARTDESK_LLM_TIMEOUT_SECONDS"
    )
    llm_max_retries: int = Field(
        default=2, ge=0, le=5, validation_alias="SMARTDESK_LLM_MAX_RETRIES"
    )
    llm_backoff_seconds: float = Field(
        default=0.5, ge=0, le=10, validation_alias="SMARTDESK_LLM_BACKOFF_SECONDS"
    )
    kb_dir: Path = Field(
        default=Path("knowledge-base/documents"), validation_alias="SMARTDESK_KB_DIR"
    )
    index_dir: Path = Field(default=Path("var/index"), validation_alias="SMARTDESK_INDEX_DIR")
    retrieval_top_k: int = Field(
        default=5, ge=1, le=50, validation_alias="SMARTDESK_RETRIEVAL_TOP_K"
    )
    # Provisional retrieval-quality gate; calibrated on the Evaluation Set in ticket 22 (VT-06).
    retrieval_min_score: float = Field(
        default=0.35, ge=0, le=1, validation_alias="SMARTDESK_RETRIEVAL_MIN_SCORE"
    )
    # Ticket 32: "hybrid" adds BM25 keyword search fused with the dense ranking (RRF). The
    # optional model reranker (either mode) reorders the top candidates with one extra call per
    # search. Both stay off until the evaluation shows they help; cosine scores drive the
    # confidence gate in every mode.
    retrieval_mode: Literal["dense", "hybrid"] = Field(
        default="dense", validation_alias="SMARTDESK_RETRIEVAL_MODE"
    )
    rerank: bool = Field(default=False, validation_alias="SMARTDESK_RERANK")
    sparse_backend: Literal["local", "qdrant"] = Field(
        default="local", validation_alias="SMARTDESK_SPARSE_BACKEND"
    )
    rerank_provider: Literal["llm", "bge"] = Field(
        default="llm", validation_alias="SMARTDESK_RERANK_PROVIDER"
    )
    model_cache_dir: Path = Field(
        default=Path("var/models"), validation_alias="SMARTDESK_MODEL_CACHE_DIR"
    )

    # The order the answer model sees hybrid or reranked passages in: "cosine" (as in dense
    # mode) or "rank" (the fused or reranked order). Dense retrieval is always cosine order.
    retrieval_passage_order: Literal["cosine", "rank"] = Field(
        default="cosine", validation_alias="SMARTDESK_RETRIEVAL_PASSAGE_ORDER"
    )
    chunk_max_chars: int = Field(
        default=1500, ge=200, le=8000, validation_alias="SMARTDESK_CHUNK_MAX_CHARS"
    )
    chunk_overlap_paragraphs: int = Field(
        default=1, ge=0, le=3, validation_alias="SMARTDESK_CHUNK_OVERLAP_PARAGRAPHS"
    )
    log_level: str = Field(default="INFO", validation_alias="SMARTDESK_LOG_LEVEL")
    # Optional LangSmith traces of each turn's workflow, never its content
    # (`observability.tracing`). LangSmith's standard variable names.
    langsmith_tracing: bool = Field(default=False, validation_alias="LANGSMITH_TRACING")
    langsmith_capture_content: bool = Field(
        default=False, validation_alias="SMARTDESK_LANGSMITH_CAPTURE_CONTENT"
    )
    langsmith_api_key: SecretStr | None = Field(default=None, validation_alias="LANGSMITH_API_KEY")
    langsmith_project: str = Field(default="smartdesk", validation_alias="LANGSMITH_PROJECT")
    langsmith_endpoint: str | None = Field(default=None, validation_alias="LANGSMITH_ENDPOINT")
    # Specialist IT and HR agents with domain-aware retrieval (ticket 33); "false" restores the
    # single answer path for comparison, or if reliability drops.
    agents: bool = Field(default=True, validation_alias="SMARTDESK_AGENTS")
    # The Creation-Request Ledger (ADR-0004): SQLite under the git-ignored var/ by default.
    ledger_path: Path = Field(
        default=Path("var/ledger/creation-requests.sqlite3"),
        validation_alias="SMARTDESK_LEDGER_PATH",
    )
    ticketing_provider: TicketingProviderName = Field(
        default="jira", validation_alias="SMARTDESK_TICKETING_PROVIDER"
    )
    jira_base_url: str | None = Field(default=None, validation_alias="SMARTDESK_JIRA_BASE_URL")
    jira_email: str | None = Field(default=None, validation_alias="SMARTDESK_JIRA_EMAIL")
    jira_api_token: SecretStr | None = Field(
        default=None, validation_alias="SMARTDESK_JIRA_API_TOKEN"
    )
    jira_project_key: str | None = Field(
        default=None, validation_alias="SMARTDESK_JIRA_PROJECT_KEY"
    )
    jira_timeout_seconds: float = Field(
        default=15.0, gt=0, le=120, validation_alias="SMARTDESK_JIRA_TIMEOUT_SECONDS"
    )

    @field_validator(
        "openai_api_key",
        "chat_model",
        "fallback_model",
        "embedding_model",
        "jira_base_url",
        "jira_email",
        "jira_api_token",
        "jira_project_key",
        mode="before",
    )
    @classmethod
    def _blank_means_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    def openai(self) -> OpenAISettings:
        """Return complete OpenAI settings, or raise `ConfigurationError` naming what's missing."""
        key, chat, embedding = self.openai_api_key, self.chat_model, self.embedding_model
        if key is None or chat is None or embedding is None:
            required = {
                "OPENAI_API_KEY": key,
                "SMARTDESK_CHAT_MODEL": chat,
                "SMARTDESK_EMBEDDING_MODEL": embedding,
            }
            missing = [name for name, value in required.items() if value is None]
            raise ConfigurationError(missing=missing, invalid=[])
        return OpenAISettings(
            api_key=key,
            chat_models=(chat,) + ((self.fallback_model,) if self.fallback_model else ()),
            embedding_model=embedding,
            timeout_seconds=self.llm_timeout_seconds,
            max_retries=self.llm_max_retries,
            backoff_seconds=self.llm_backoff_seconds,
        )

    def jira(self) -> JiraSettings:
        """Return complete Jira settings, or raise `ConfigurationError` naming what's wrong."""
        url, email, token, key = (
            self.jira_base_url,
            self.jira_email,
            self.jira_api_token,
            self.jira_project_key,
        )
        if url is None or email is None or token is None or key is None:
            required = {
                "SMARTDESK_JIRA_BASE_URL": url,
                "SMARTDESK_JIRA_EMAIL": email,
                "SMARTDESK_JIRA_API_TOKEN": token,
                "SMARTDESK_JIRA_PROJECT_KEY": key,
            }
            missing = [name for name, value in required.items() if value is None]
            raise ConfigurationError(missing=missing, invalid=[])
        invalid = []
        url = url.strip().rstrip("/")
        if not url.startswith("https://") or " " in url:
            invalid.append("SMARTDESK_JIRA_BASE_URL (must be an https:// address)")
        if "@" not in email:
            invalid.append("SMARTDESK_JIRA_EMAIL")
        if not key.strip().isalnum():
            invalid.append("SMARTDESK_JIRA_PROJECT_KEY")
        if invalid:
            raise ConfigurationError(missing=[], invalid=invalid)
        return JiraSettings(
            base_url=url,
            email=email.strip(),
            api_token=token,
            project_key=key.strip().upper(),
            timeout_seconds=self.jira_timeout_seconds,
        )


def load_settings(env_file: str | None = ".env", *, check_provider: bool = True) -> Settings:
    """Load and validate settings from the environment and, optionally, a .env file.

    With `check_provider`, settings required by the chosen provider are also checked.
    """
    try:
        settings = Settings(_env_file=env_file)  # type: ignore[call-arg]
    except ValidationError as exc:
        missing: list[str] = []
        invalid: list[str] = []
        for error in exc.errors(include_input=False, include_url=False):
            name = str(error["loc"][0]) if error["loc"] else "unknown"
            (missing if error["type"] == "missing" else invalid).append(name)
        raise ConfigurationError(missing=missing, invalid=invalid) from None
    if check_provider and settings.llm_provider == "openai":
        settings.openai()
    return settings
