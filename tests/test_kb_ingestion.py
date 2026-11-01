"""Knowledge Base validation and structure-aware chunking (ticket 14, seam 4, D-21, ADR-0007)."""

from pathlib import Path

import pytest

from smartdesk.kb.chunking import ChunkingConfig, chunk_document
from smartdesk.kb.documents import KBValidationError, load_documents, parse_document
from smartdesk.retrieval.index import load_chunks

FIXTURES = Path(__file__).parent / "fixtures" / "kb"
REAL_KB = Path(__file__).parents[1] / "knowledge-base" / "documents"

VALID_FRONT_MATTER = """---
document_id: T-01
title: Test Doc
domain: IT Support
category: IT
version: "1.0"
effective_date: "2026-04-01"
owner: Test
review_status: approved
source: "Test"
external_facts: []
---
"""


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_only_approved_documents_are_loaded() -> None:
    documents = load_documents(FIXTURES)

    assert sorted(d.metadata.document_id for d in documents) == ["FX-HR-01", "FX-IT-01"]


@pytest.mark.parametrize(
    ("front_matter", "body", "expected_problem"),
    [
        (VALID_FRONT_MATTER.replace("title: Test Doc\n", ""), "# T\n\n## A\n\ntext\n", "title"),
        (
            VALID_FRONT_MATTER.replace("IT Support", "Facilities"),
            "# Test Doc\n\n## A\n\nx\n",
            "domain",
        ),
        (
            VALID_FRONT_MATTER.replace("category: IT", "category: Ops"),
            "# Test Doc\n\n## A\n\nx\n",
            "category",
        ),
        (VALID_FRONT_MATTER, "# Test Doc\n\n## Empty section\n\n## B\n\ntext\n", "empty section"),
        (VALID_FRONT_MATTER, "No heading at all\n", "title heading"),
    ],
)
def test_invalid_documents_are_rejected_with_a_clear_reason(
    tmp_path: Path, front_matter: str, body: str, expected_problem: str
) -> None:
    path = _write(tmp_path, "doc.md", front_matter + "\n" + body)

    with pytest.raises(KBValidationError) as excinfo:
        parse_document(path, tmp_path)
    assert expected_problem in str(excinfo.value)


def test_duplicate_document_ids_are_rejected(tmp_path: Path) -> None:
    body = "\n# Test Doc\n\n## A\n\ntext\n"
    _write(tmp_path, "one.md", VALID_FRONT_MATTER + body)
    _write(tmp_path, "two.md", VALID_FRONT_MATTER + body)

    with pytest.raises(KBValidationError) as excinfo:
        load_documents(tmp_path)
    assert "duplicate document_id T-01" in str(excinfo.value)


def _chunks_by_section(document_id: str) -> dict[str, str]:
    document = next(d for d in load_documents(FIXTURES) if d.metadata.document_id == document_id)
    return {" > ".join(c.section_path): c.text for c in chunk_document(document, ChunkingConfig())}


def test_sections_become_chunks_and_each_faq_entry_stays_together() -> None:
    sections = _chunks_by_section("FX-IT-01")

    assert list(sections) == [
        "Purpose and scope",
        "Resetting your password",
        "Setting up MFA",
        "FAQ > Can I reuse an old password?",
        "FAQ > Is SMS allowed for MFA?",
    ]
    faq = sections["FAQ > Can I reuse an old password?"]
    assert "Can I reuse an old password?" in faq and "Choose a new passphrase." in faq


def test_every_chunk_starts_with_a_context_header() -> None:
    sections = _chunks_by_section("FX-IT-01")

    assert sections["Setting up MFA"].startswith("Passwords and MFA > Setting up MFA\n")


def test_long_sections_split_at_paragraph_boundaries_with_overlap() -> None:
    document = next(d for d in load_documents(FIXTURES) if d.metadata.document_id == "FX-HR-01")
    config = ChunkingConfig(max_chars=200, overlap_paragraphs=1)

    earned = [c for c in chunk_document(document, config) if c.section_path == ("Earned leave",)]

    assert len(earned) >= 2
    first_body, second_body = (c.text.split("\n", 1)[1] for c in earned[:2])
    last_paragraph_of_first = first_body.strip().split("\n\n")[-1]
    assert second_body.strip().startswith(last_paragraph_of_first)  # overlap
    assert all(len(c.text) <= 200 + 80 for c in earned)  # cap plus the header


def test_chunks_carry_full_traceability_metadata() -> None:
    document = next(d for d in load_documents(FIXTURES) if d.metadata.document_id == "FX-IT-01")
    chunk = chunk_document(document, ChunkingConfig())[1]

    assert chunk.document_id == "FX-IT-01"
    assert chunk.title == "Passwords and MFA"
    assert chunk.section_path == ("Resetting your password",)
    assert (chunk.domain, chunk.category) == ("IT Support", "IT")
    assert (chunk.version, chunk.effective_date) == ("1.0", "2026-04-01")
    assert chunk.source_path == "it-support/FX-IT-01-passwords.md"


def test_chunk_ids_are_reproducible_and_stable_when_other_sections_change(tmp_path: Path) -> None:
    original = (FIXTURES / "it-support" / "FX-IT-01-passwords.md").read_text(encoding="utf-8")
    first = chunk_document(parse_document(_write(tmp_path, "a.md", original), tmp_path))
    again = chunk_document(parse_document(_write(tmp_path, "a.md", original), tmp_path))
    edited_text = original.replace("scan the QR code", "scan the QR code shown on screen")
    edited = chunk_document(parse_document(_write(tmp_path, "a.md", edited_text), tmp_path))

    assert [c.chunk_id for c in first] == [c.chunk_id for c in again]
    assert [c.content_hash for c in first] == [c.content_hash for c in again]
    assert [c.chunk_id for c in first] == [c.chunk_id for c in edited]
    changed = [
        a.chunk_id for a, b in zip(first, edited, strict=True) if a.content_hash != b.content_hash
    ]
    assert changed == ["FX-IT-01#setting-up-mfa"]


def test_the_real_knowledge_base_passes_validation_with_enough_chunks() -> None:
    documents = load_documents(REAL_KB)
    chunks = [c for d in documents for c in chunk_document(d, ChunkingConfig())]

    assert len(documents) == 18
    assert {d.metadata.domain for d in documents} == {
        "IT Support",
        "HR Policies",
        "Onboarding",
        "Payroll & Compensation",
    }
    assert len(chunks) >= 50  # internal criterion C-01
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_duplicate_chunk_ids_are_rejected(tmp_path: Path) -> None:
    body = "\n# Test Doc\n\n## FAQ\n\n### How?\n\nOne way.\n\n### How?\n\nAnother way.\n"
    (tmp_path / "doc.md").write_text(VALID_FRONT_MATTER + body, encoding="utf-8")

    with pytest.raises(KBValidationError) as excinfo:
        load_chunks(tmp_path, ChunkingConfig())
    assert "duplicate chunk ID T-01#faq-how" in str(excinfo.value)


def test_headings_without_usable_id_characters_are_rejected(tmp_path: Path) -> None:
    body = "\n# Test Doc\n\n## ???\n\nSome text.\n"
    (tmp_path / "doc.md").write_text(VALID_FRONT_MATTER + body, encoding="utf-8")

    with pytest.raises(KBValidationError) as excinfo:
        load_chunks(tmp_path, ChunkingConfig())
    assert "no usable ID characters" in str(excinfo.value)


def test_an_oversized_paragraph_is_kept_whole_and_never_truncated(tmp_path: Path) -> None:
    long_paragraph = " ".join(f"word{i}" for i in range(400))  # far beyond the cap
    body = f"\n# Test Doc\n\n## Long section\n\n{long_paragraph}\n\nShort tail.\n"
    path = _write(tmp_path, "doc.md", VALID_FRONT_MATTER + body)

    chunks = chunk_document(parse_document(path, tmp_path), ChunkingConfig(max_chars=300))
    long_parts = [c for c in chunks if c.section_path == ("Long section",)]

    assert long_paragraph in long_parts[0].text  # whole, even though it exceeds max_chars
    assert "Short tail." in long_parts[-1].text
    combined = "\n".join(c.text for c in long_parts)
    assert all(f"word{i} " in combined or f"word{i}" in combined for i in range(400))


def test_unquoted_versions_are_rejected_so_they_cannot_change_silently(tmp_path: Path) -> None:
    front = VALID_FRONT_MATTER.replace('version: "1.0"', "version: 1.10")
    path = _write(tmp_path, "doc.md", front + "\n# Test Doc\n\n## A\n\ntext\n")

    with pytest.raises(KBValidationError) as excinfo:
        parse_document(path, tmp_path)
    assert "quoted string" in str(excinfo.value)


def test_effective_date_must_be_a_real_date(tmp_path: Path) -> None:
    front = VALID_FRONT_MATTER.replace('"2026-04-01"', '"next April"')
    path = _write(tmp_path, "doc.md", front + "\n# Test Doc\n\n## A\n\ntext\n")

    with pytest.raises(KBValidationError) as excinfo:
        parse_document(path, tmp_path)
    assert "effective_date" in str(excinfo.value)
