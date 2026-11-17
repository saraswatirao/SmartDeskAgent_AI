"""Builds the Application Service and its adapters from validated settings."""

from typing import cast

from pydantic import SecretStr

from smartdesk.answering.engine import AnswerEngine
from smartdesk.app.service import ApplicationService, TicketingMode
from smartdesk.config import ConfigurationError, OpenAISettings, Settings
from smartdesk.drafting.ledger import SqliteLedger
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import OfflineLLM
from smartdesk.llm.openai_client import OpenAIModelClient
from smartdesk.llm.provider import EmbeddingProvider
from smartdesk.llm.resilient import ResilientLLM
from smartdesk.observability import tracing
from smartdesk.retrieval.index import expectations_for, open_index
from smartdesk.retrieval.rerank import BGEReranker, LLMReranker
from smartdesk.ticketing.jira import JiraTicketing
from smartdesk.ticketing.jira_client import JiraClient
from smartdesk.ticketing.mock import InMemoryTicketing
from smartdesk.ticketing.models import Ticketing
from smartdesk.ticketing.traced import TracedTicketing

# Free-text replies are used only for small talk. Company facts come only from grounded
# Knowledge Base answers (D-08), so these replies must never state them.
SMALL_TALK_INSTRUCTIONS = (
    "You are SmartDesk, NovaTech's IT and HR help desk assistant. Reply briefly, warmly and "
    "professionally to greetings, thanks and other small talk, and offer help with IT, HR, "
    "onboarding or payroll questions. Never state NovaTech policies, procedures, numbers, "
    "names, contacts or links in these replies, and never guess them."
)


def build_openai_client(api_key: SecretStr, timeout_seconds: float) -> OpenAIModelClient:
    """The single place an OpenAI client is built from settings."""
    return OpenAIModelClient(api_key=api_key.get_secret_value(), timeout_seconds=timeout_seconds)


def _resilient_llm(openai: OpenAISettings) -> ResilientLLM:
    return ResilientLLM(
        build_openai_client(openai.api_key, openai.timeout_seconds),
        chat_models=openai.chat_models,
        embedding_model=openai.embedding_model,
        reply_instructions=SMALL_TALK_INSTRUCTIONS,
        max_retries=openai.max_retries,
        backoff_seconds=openai.backoff_seconds,
    )


def build_llm(settings: Settings) -> ResilientLLM:
    """The real chat and embedding provider, for tools that need one outside the app."""
    if settings.llm_provider != "openai":
        raise ConfigurationError(missing=[], invalid=["SMARTDESK_LLM_PROVIDER (needs openai)"])
    return _resilient_llm(settings.openai())


def build_embedder(settings: Settings) -> EmbeddingProvider:
    """The real embedding provider; indexing always needs one (never the offline mode)."""
    if settings.llm_provider != "openai":
        raise ConfigurationError(missing=[], invalid=["SMARTDESK_LLM_PROVIDER (needs openai)"])
    return _resilient_llm(settings.openai())


def chunking_config(settings: Settings) -> ChunkingConfig:
    return ChunkingConfig(
        max_chars=settings.chunk_max_chars,
        overlap_paragraphs=settings.chunk_overlap_paragraphs,
    )


def build_ticketing(settings: Settings) -> tuple[Ticketing, TicketingMode]:
    """The configured ticketing adapter. With "jira", missing settings or a failed Jira login
    stop startup with a clear error; SmartDesk never falls back to the mock by itself."""
    match settings.ticketing_provider:
        case "mock":
            return InMemoryTicketing(), "mock"
        case "jira":
            jira = settings.jira()
            return JiraTicketing.connect(JiraClient(jira), jira.project_key), "jira"


def configure_tracing(settings: Settings) -> None:
    """Optional LangSmith tracing. A missing key leaves the app running, untraced."""
    if not settings.langsmith_tracing:
        tracing.configure(api_key=None, project="")
    elif settings.langsmith_api_key is None:
        tracing.disable_after_missing_key()
    else:
        tracing.configure(
            api_key=settings.langsmith_api_key.get_secret_value(),
            project=settings.langsmith_project,
            endpoint=settings.langsmith_endpoint,
            capture_content=settings.langsmith_capture_content,
            secrets=tuple(
                value.get_secret_value()
                for value in (
                    settings.langsmith_api_key,
                    settings.openai_api_key,
                    settings.jira_api_token,
                )
                if value is not None
            ),
        )


def build_service(settings: Settings) -> ApplicationService:
    """Build the service; with a real provider, a missing, stale or incompatible index fails here.

    Offline mode has no embedding model, so it has no retrieval and skips the index check.
    """
    configure_tracing(settings)
    match settings.llm_provider:
        case "offline":
            return ApplicationService(
                llm=OfflineLLM(),
                require_auth=True,
                feedback_path=settings.feedback_db_path,
                conversation_path=settings.conversation_db_path,
            )
        case "openai":
            openai = settings.openai()
            llm = _resilient_llm(openai)
            expected = expectations_for(
                settings.kb_dir, openai.embedding_model, chunking_config(settings)
            )
            reranker = (
                BGEReranker(settings.model_cache_dir)
                if settings.rerank and settings.rerank_provider == "bge"
                else LLMReranker(llm)
                if settings.rerank
                else None
            )
            retriever = open_index(
                settings.index_dir,
                llm,
                expected,
                settings.retrieval_top_k,
                mode=settings.retrieval_mode,
                sparse_backend=settings.sparse_backend,
                model_cache_dir=settings.model_cache_dir,
                reranker=reranker,
                keyword_floor=settings.retrieval_min_score,  # keywords can't add weak passages
                passage_order=settings.retrieval_passage_order,
            )
            answers = AnswerEngine(llm, retriever, min_score=settings.retrieval_min_score)
            try:
                ticketing, mode = build_ticketing(settings)
            except Exception:
                answers.close()  # release the index lock before failing
                raise
            if tracing.enabled():
                ticketing = cast(Ticketing, TracedTicketing(ticketing, mode))
            # Attempts a previous run left in flight become uncertain, then get one lookup.
            ledger = SqliteLedger(settings.ledger_path)
            ledger.recover_after_restart()
            service = ApplicationService(
                llm=llm,
                answers=answers,
                ticketing=ticketing,
                ticketing_mode=mode,
                ledger=ledger,
                agents=settings.agents,
                require_auth=True,
                feedback_path=settings.feedback_db_path,
                conversation_path=settings.conversation_db_path,
            )
            service.reconcile_on_startup()
            return service
