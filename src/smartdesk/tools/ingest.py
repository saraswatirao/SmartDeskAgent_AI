"""Build the retrieval index from the approved Knowledge Base (ticket 14, D-21).

Usage:
    uv run python -m smartdesk.tools.ingest                          # validate, embed, index
    uv run python -m smartdesk.tools.ingest --query "reset password" # then run a test search

Uses the configured embedding model (real API calls; embedding the whole KB costs a fraction of
a cent). Stop the SmartDesk app first: the local index folder can only be open in one process.
"""

import argparse
import sys

from smartdesk.app.factory import build_embedder, chunking_config
from smartdesk.config import ConfigurationError, load_settings
from smartdesk.kb.documents import KBValidationError
from smartdesk.llm.errors import LLMUnavailableError
from smartdesk.retrieval.index import (
    IndexExpectations,
    IndexReplacementError,
    IndexUnavailableError,
    build_index,
    open_index,
)


def main(argv: list[str] | None = None, env_file: str | None = ".env") -> int:
    parser = argparse.ArgumentParser(description="Build the SmartDesk retrieval index.")
    parser.add_argument("--query", help="run a test search after building")
    args = parser.parse_args(argv)

    try:
        settings = load_settings(env_file)
        embedder = build_embedder(settings)
        openai = settings.openai()
    except ConfigurationError as exc:
        print(exc)
        return 2

    try:
        manifest = build_index(
            settings.kb_dir,
            settings.index_dir,
            embedder,
            openai.embedding_model,
            chunking_config(settings),
        )
    except KBValidationError as exc:
        print(exc)
        print("Nothing was indexed; the previous index (if any) is unchanged.")
        return 1
    except LLMUnavailableError as exc:
        print(f"Embedding failed ({exc.reason}). The previous index (if any) is unchanged.")
        return 1
    except IndexReplacementError as exc:
        print(f"Index NOT updated. {exc}")
        return 1
    except (OSError, ValueError) as exc:
        print(f"Index NOT updated ({type(exc).__name__}: {exc}).")
        return 1

    print(
        f"Indexed {len(manifest.documents)} approved documents as {manifest.chunk_count} chunks "
        f"into {settings.index_dir}"
    )
    print(f"  Embedding model: {manifest.embedding_model} (dimension {manifest.dimension})")
    print(f"  KB fingerprint: {manifest.kb_fingerprint}")
    for domain, count in sorted(manifest.domain_chunk_counts.items()):
        print(f"  {domain}: {count}")

    if args.query:
        expected = IndexExpectations(
            openai.embedding_model, manifest.kb_fingerprint, chunking_config(settings)
        )
        try:
            retriever = open_index(settings.index_dir, embedder, expected, settings.retrieval_top_k)
        except IndexUnavailableError as exc:
            print(f"\nTest search skipped: {exc}")
            return 1
        with retriever:
            print(f'\nTop {settings.retrieval_top_k} for "{args.query}":')
            for hit in retriever.search(args.query):
                path = " > ".join(hit.chunk.section_path)
                print(f"  {hit.score:.3f}  {hit.chunk.title} > {path}  ({hit.chunk.source_path})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
