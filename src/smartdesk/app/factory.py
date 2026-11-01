"""Builds the Application Service and its adapters from validated settings."""

from pydantic import SecretStr

from smartdesk.app.service import ApplicationService
from smartdesk.config import Settings
from smartdesk.llm.fake import OfflineLLM
from smartdesk.llm.openai_client import OpenAIModelClient
from smartdesk.llm.provider import LLMProvider
from smartdesk.llm.resilient import ResilientLLM

# Until the Knowledge Base answer flow exists (tickets 14-16), free-text replies must not state
# company facts that could be invented (D-08).
DEVELOPMENT_REPLY_INSTRUCTIONS = (
    "You are SmartDesk, NovaTech's IT and HR help desk assistant, currently in development. "
    "The NovaTech knowledge base is not connected yet. Do not state any NovaTech-specific "
    "policies, procedures, numbers, names, contacts or links, and do not guess them. "
    "Keep replies short, polite and professional, and say that policy answers will be "
    "available once the knowledge base is connected."
)


def build_openai_client(api_key: SecretStr, timeout_seconds: float) -> OpenAIModelClient:
    """The single place an OpenAI client is built from settings."""
    return OpenAIModelClient(api_key=api_key.get_secret_value(), timeout_seconds=timeout_seconds)


def build_llm(settings: Settings) -> LLMProvider:
    match settings.llm_provider:
        case "offline":
            return OfflineLLM()
        case "openai":
            openai = settings.openai()
            return ResilientLLM(
                build_openai_client(openai.api_key, openai.timeout_seconds),
                chat_models=openai.chat_models,
                embedding_model=openai.embedding_model,
                reply_instructions=DEVELOPMENT_REPLY_INSTRUCTIONS,
                max_retries=openai.max_retries,
                backoff_seconds=openai.backoff_seconds,
            )


def build_service(settings: Settings) -> ApplicationService:
    return ApplicationService(llm=build_llm(settings))
