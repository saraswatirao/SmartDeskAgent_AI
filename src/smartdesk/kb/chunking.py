"""Structure-aware chunking with reproducible chunk IDs (D-21, ADR-0007, AC-H6).

- The purpose-and-scope paragraph, each level-2 section, and each FAQ question with its answer
  become Chunks.
- Sections longer than `max_chars` are split at paragraph boundaries, with the last
  `overlap_paragraphs` paragraphs repeated at the start of the next part.
- Each Chunk's text starts with a context header ("Title > Section"), so it's self-explanatory
  when retrieved on its own.
- Chunk IDs derive from the document ID and heading slugs, so they are identical across identical
  builds and don't change when another section is edited. `content_hash` detects text changes.
  `chunk_id_problems` reports duplicate or empty IDs, which ingestion treats as validation errors.
- `max_chars` is a target, not a truncation limit: content is never cut. A single paragraph (or
  FAQ answer) longer than `max_chars` becomes one Chunk of its full length.
"""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass

from pydantic import BaseModel

from smartdesk.kb.documents import Category, Domain, KBDocument

PURPOSE_HEADING = "Purpose and scope"


@dataclass(frozen=True)
class ChunkingConfig:
    max_chars: int = 1500
    overlap_paragraphs: int = 1


class Chunk(BaseModel, frozen=True):
    chunk_id: str
    document_id: str
    title: str
    section_path: tuple[str, ...]
    domain: Domain
    category: Category
    version: str
    effective_date: str
    source_path: str  # KB file, relative to the Knowledge Base root
    text: str
    content_hash: str


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _split_paragraphs(body: str, config: ChunkingConfig) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    parts: list[list[str]] = []
    current: list[str] = []
    for paragraph in paragraphs:
        candidate = "\n\n".join([*current, paragraph])
        new_content = len(current) > config.overlap_paragraphs or not parts
        if current and len(candidate) > config.max_chars and new_content:
            parts.append(current)
            current = current[-config.overlap_paragraphs :] if config.overlap_paragraphs else []
        current = [*current, paragraph]
    if current:
        parts.append(current)
    return ["\n\n".join(part) for part in parts]


def chunk_document(document: KBDocument, config: ChunkingConfig | None = None) -> list[Chunk]:
    config = config or ChunkingConfig()
    meta = document.metadata
    pieces: list[tuple[tuple[str, ...], str, str]] = []  # (section_path, slug, body)

    if document.purpose:
        pieces.append(((PURPOSE_HEADING,), _slug(PURPOSE_HEADING), document.purpose))
    for section in document.sections:
        if section.faq_entries:
            for question, answer in section.faq_entries:
                path = (section.heading, question)
                pieces.append((path, f"faq-{_slug(question)}", f"{question}\n\n{answer}"))
        else:
            for index, part in enumerate(_split_paragraphs(section.body, config), start=1):
                slug = _slug(section.heading) + (f"-part-{index}" if index > 1 else "")
                pieces.append(((section.heading,), slug, part))

    chunks: list[Chunk] = []
    for section_path, slug, body in pieces:
        text = f"{meta.title} > {' > '.join(section_path)}\n{body}"
        chunks.append(
            Chunk(
                chunk_id=f"{meta.document_id}#{slug}",
                document_id=meta.document_id,
                title=meta.title,
                section_path=section_path,
                domain=meta.domain,
                category=meta.category,
                version=meta.version,
                effective_date=meta.effective_date.isoformat(),
                source_path=document.relative_path,
                text=text,
                content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
            )
        )
    return chunks


def chunk_id_problems(chunks: list[Chunk]) -> list[str]:
    """Duplicate or empty chunk IDs would silently overwrite Chunks in the index."""
    problems = [
        f"{c.source_path}: section {' > '.join(c.section_path)!r} has no usable ID characters"
        for c in chunks
        if c.chunk_id.endswith(("#", "#faq-"))
    ]
    for chunk_id, count in Counter(c.chunk_id for c in chunks).items():
        if count > 1:
            problems.append(f"duplicate chunk ID {chunk_id} ({count} sections share this heading)")
    return problems
