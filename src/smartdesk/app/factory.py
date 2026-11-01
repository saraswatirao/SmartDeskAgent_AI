"""Builds the Application Service and its adapters from validated settings."""

from smartdesk.app.service import ApplicationService
from smartdesk.config import Settings
from smartdesk.llm.fake import OfflineLLM
from smartdesk.llm.provider import LLMProvider


def build_llm(settings: Settings) -> LLMProvider:
    match settings.llm_provider:
        case "offline":
            return OfflineLLM()


def build_service(settings: Settings) -> ApplicationService:
    return ApplicationService(llm=build_llm(settings))
