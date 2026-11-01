"""On-demand model access check (ticket 05, VT-02).

Usage:
    uv run python -m smartdesk.tools.check_models            # list models visible to the key
    uv run python -m smartdesk.tools.check_models --smoke    # also make 2-3 tiny test calls

Reads OPENAI_API_KEY and the SMARTDESK_*_MODEL settings from the environment or `.env`.
Never prints the key. `--smoke` makes real API calls, which cost a very small amount.
"""

import argparse
import sys
import time

from pydantic import BaseModel

from smartdesk.app.factory import DEVELOPMENT_REPLY_INSTRUCTIONS, build_openai_client
from smartdesk.config import ConfigurationError, OpenAISettings, Settings, load_settings
from smartdesk.llm.errors import LLMUnavailableError, ModelError
from smartdesk.llm.openai_client import OpenAIModelClient
from smartdesk.llm.provider import Turn
from smartdesk.llm.resilient import ResilientLLM


class _Ping(BaseModel):
    ok: bool
    word: str


def _model_status(model: str | None, available: list[str]) -> str:
    if model is None:
        return "not set"
    return "available" if model in available else "NOT VISIBLE to this key"


def _smoke(client: OpenAIModelClient, openai: OpenAISettings) -> int:
    print("\nSmoke test (real calls):")
    conversation = [Turn(role="employee", content="Reply with ok=true and the word 'ready'.")]
    exit_code = 0
    for model in openai.chat_models:
        llm = ResilientLLM(
            client,
            chat_models=[model],
            embedding_model=openai.embedding_model,
            reply_instructions=DEVELOPMENT_REPLY_INSTRUCTIONS,
            max_retries=0,
        )
        started = time.perf_counter()
        try:
            result = llm.structured(conversation, _Ping, instructions="Return the requested JSON.")
            elapsed = (time.perf_counter() - started) * 1000
            print(f"  structured output via {model}: OK ({result.word!r}, {elapsed:.0f} ms)")
        except LLMUnavailableError as exc:
            print(f"  structured output via {model}: FAILED ({exc.reason})")
            exit_code = 1
    llm = ResilientLLM(
        client,
        chat_models=openai.chat_models,
        embedding_model=openai.embedding_model,
        reply_instructions=DEVELOPMENT_REPLY_INSTRUCTIONS,
        max_retries=0,
    )
    started = time.perf_counter()
    try:
        vectors = llm.embed(["hello"])
        elapsed = (time.perf_counter() - started) * 1000
        print(
            f"  embeddings via {openai.embedding_model}: OK "
            f"(dimension {len(vectors[0])}, {elapsed:.0f} ms)"
        )
    except LLMUnavailableError as exc:
        print(f"  embeddings via {openai.embedding_model}: FAILED ({exc.reason})")
        exit_code = 1
    return exit_code


def main(argv: list[str] | None = None, env_file: str | None = ".env") -> int:
    parser = argparse.ArgumentParser(description="On-demand OpenAI model access check.")
    parser.add_argument("--smoke", action="store_true", help="make tiny real test calls")
    args = parser.parse_args(argv)

    try:
        # Model IDs may not be chosen yet, so provider completeness isn't required to list models.
        settings: Settings = load_settings(env_file, check_provider=False)
    except ConfigurationError as exc:
        print(exc)
        return 2
    if settings.openai_api_key is None:
        print("OPENAI_API_KEY is not set (in .env or the environment).")
        return 2

    client = build_openai_client(settings.openai_api_key, settings.llm_timeout_seconds)
    try:
        available = client.list_models()
    except ModelError as exc:
        print(f"Could not list models: {exc}")
        return 1

    print(f"Models visible to this API key: {len(available)}")
    print("  Embedding models:", ", ".join(m for m in available if "embedding" in m) or "none")
    print("  Other models:", ", ".join(m for m in available if "embedding" not in m) or "none")

    print("\nConfigured models:")
    for name, model in (
        ("SMARTDESK_CHAT_MODEL", settings.chat_model),
        ("SMARTDESK_FALLBACK_MODEL", settings.fallback_model),
        ("SMARTDESK_EMBEDDING_MODEL", settings.embedding_model),
    ):
        print(f"  {name} = {model or '-'}  [{_model_status(model, available)}]")

    if not args.smoke:
        return 0
    try:
        openai = settings.openai()
    except ConfigurationError as exc:
        print(f"\n{exc}")
        return 2
    return _smoke(client, openai)


if __name__ == "__main__":
    sys.exit(main())
