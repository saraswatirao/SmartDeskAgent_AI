"""Loading and validating Knowledge Base documents (D-21, D-25, AC-H5).

Each document is Markdown with YAML front matter (see knowledge-base/planning/document-plan.md).
Validation problems are collected across all documents and reported together. Only documents
with `review_status: approved` are returned for indexing.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ValidationError, field_validator

Domain = Literal["IT Support", "HR Policies", "Onboarding", "Payroll & Compensation"]
Category = Literal["IT", "HR"]
ReviewStatus = Literal["draft", "approved"]


class DocumentMetadata(BaseModel):
    document_id: str
    title: str
    domain: Domain
    category: Category
    version: str
    effective_date: date  # ISO date, e.g. "2026-04-01"
    owner: str
    review_status: ReviewStatus
    source: str
    external_facts: list[str]

    @field_validator("version", mode="before")
    @classmethod
    def _version_is_quoted(cls, value: object) -> object:
        # Unquoted YAML like 1.10 becomes the float 1.1, silently changing the version.
        if not isinstance(value, str):
            raise ValueError('must be a quoted string, e.g. "1.0"')
        return value


@dataclass(frozen=True)
class Section:
    """A level-2 section. FAQ entries are kept as (question, answer) pairs."""

    heading: str
    body: str
    faq_entries: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class KBDocument:
    metadata: DocumentMetadata
    relative_path: str  # POSIX path relative to the Knowledge Base root
    purpose: str  # text between the title and the first section
    sections: tuple[Section, ...]


class KBValidationError(Exception):
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("Knowledge Base validation failed:\n  - " + "\n  - ".join(problems))


def _split_front_matter(text: str, name: str) -> tuple[dict[str, object], str]:
    if not text.startswith("---\n"):
        raise KBValidationError([f"{name}: missing YAML front matter"])
    try:
        _, raw, body = text.split("---\n", 2)
    except ValueError:
        raise KBValidationError([f"{name}: unterminated YAML front matter"]) from None
    data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        raise KBValidationError([f"{name}: front matter is not a mapping"])
    return {str(k): v for k, v in data.items()}, body


def _metadata(data: dict[str, object], name: str) -> DocumentMetadata:
    try:
        return DocumentMetadata.model_validate(data)
    except ValidationError as exc:
        problems = []
        for error in exc.errors(include_url=False):
            field = ".".join(str(part) for part in error["loc"])
            if error["type"] == "missing":
                problems.append(f"{name}: missing field '{field}'")
            else:
                problems.append(f"{name}: invalid {field} {error.get('input')!r} ({error['msg']})")
        raise KBValidationError(problems) from None


def _sections(body: str, name: str) -> tuple[str, str, tuple[Section, ...]]:
    lines = body.strip("\n").splitlines()
    title_index = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if title_index is None:
        raise KBValidationError([f"{name}: missing title heading ('# ...')"])
    title = lines[title_index][2:].strip()

    purpose: list[str] = []
    raw_sections: list[tuple[str, list[str]]] = []
    for line in lines[title_index + 1 :]:
        if line.startswith("## "):
            raw_sections.append((line[3:].strip(), []))
        elif raw_sections:
            raw_sections[-1][1].append(line)
        else:
            purpose.append(line)

    problems: list[str] = []
    sections: list[Section] = []
    for heading, content in raw_sections:
        text = "\n".join(content).strip()
        if heading == "FAQ":
            entries = _faq_entries(text)
            if not entries or any(not answer for _, answer in entries):
                problems.append(f"{name}: empty section '{heading}' or an FAQ entry without answer")
            sections.append(Section(heading, "", tuple(entries)))
        else:
            if not text:
                problems.append(f"{name}: empty section '{heading}'")
            sections.append(Section(heading, text))
    if not sections:
        problems.append(f"{name}: no sections ('## ...')")
    if problems:
        raise KBValidationError(problems)
    return title, "\n".join(purpose).strip(), tuple(sections)


def _faq_entries(text: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("### "):
            entries.append((line[4:].strip(), []))
        elif entries:
            entries[-1][1].append(line)
    return [(question, "\n".join(answer).strip()) for question, answer in entries]


def parse_document(path: Path, root: Path) -> KBDocument:
    """Parse and validate one document; raises `KBValidationError` on any problem."""
    name = path.relative_to(root).as_posix()
    data, body = _split_front_matter(path.read_text(encoding="utf-8"), name)
    metadata = _metadata(data, name)
    title, purpose, sections = _sections(body, name)
    if title != metadata.title:
        raise KBValidationError([f"{name}: title heading does not match front matter title"])
    return KBDocument(metadata, name, purpose, sections)


def load_documents(root: Path) -> list[KBDocument]:
    """Validate every document under `root` and return the approved ones, sorted by ID."""
    problems: list[str] = []
    documents: list[KBDocument] = []
    for path in sorted(root.rglob("*.md")):
        try:
            documents.append(parse_document(path, root))
        except KBValidationError as exc:
            problems.extend(exc.problems)
    seen: dict[str, str] = {}
    for document in documents:
        doc_id = document.metadata.document_id
        if doc_id in seen:
            problems.append(
                f"duplicate document_id {doc_id} in {seen[doc_id]} and {document.relative_path}"
            )
        seen[doc_id] = document.relative_path
    if problems:
        raise KBValidationError(problems)
    approved = [d for d in documents if d.metadata.review_status == "approved"]
    return sorted(approved, key=lambda d: d.metadata.document_id)
