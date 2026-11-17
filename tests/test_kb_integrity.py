"""The real Knowledge Base keeps its authoring rules as it grows (D-25, Gap Register)."""

import re
from pathlib import Path

import pytest
import yaml

from smartdesk.kb.chunking import Chunk, ChunkingConfig
from smartdesk.kb.documents import load_documents
from smartdesk.retrieval.index import load_chunks

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "knowledge-base" / "documents"
FACT_SHEET = ROOT / "knowledge-base" / "reference" / "company-fact-sheet.yaml"
EVALUATION = ROOT / "evaluation"

DOMAIN_RULES = {
    "IT": ("IT Support", "it-support", {"IT"}),
    "HR": ("HR Policies", "hr-policies", {"HR"}),
    "ON": ("Onboarding", "onboarding", {"IT", "HR"}),
    "PAY": ("Payroll & Compensation", "payroll-compensation", {"HR"}),
}

# Words that would answer, or hint at, a deliberate gap. They may appear only in the neutral
# scope note a near-miss document opens with. "referral" is left out: it also means a referral to
# counselling, and the bonus is matched instead.
GAP_TERMS = re.compile(
    r"\b(encash\w*|sabbaticals?|parking|relocat\w+|printers?|monitors?|flicker\w*|gym|gyms"
    r"|fitness|chromebooks?|chromeos|unpaid|outside india|corporate cards?|referral bonus\w*"
    r"|bank account your salary|international business travel)\b",
    re.IGNORECASE,
)


@pytest.fixture(scope="module")
def chunks() -> list[Chunk]:
    return load_chunks(DOCS, ChunkingConfig())[1]


def test_metadata_follows_the_conventions_of_each_domain() -> None:
    documents = load_documents(DOCS)

    assert len({d.metadata.document_id for d in documents}) == len(documents)
    for document in documents:
        meta = document.metadata
        prefix = meta.document_id.split("-")[0]
        domain, folder, categories = DOMAIN_RULES[prefix]
        assert re.fullmatch(r"[A-Z]+-\d{2}", meta.document_id)
        assert meta.domain == domain, meta.document_id
        assert meta.category in categories, meta.document_id
        assert document.relative_path.startswith(f"{folder}/{meta.document_id}-")
        assert "(fictional)" in meta.owner, meta.document_id
        assert meta.source.startswith("Synthetic"), meta.document_id


def test_every_contact_comes_from_the_fact_sheet(chunks: list[Chunk]) -> None:
    sheet = FACT_SHEET.read_text(encoding="utf-8")
    for chunk in chunks:
        found = re.findall(r"[\w.-]+@[\w.-]+\.\w+|https?://[\w.-]+", chunk.text)
        found += re.findall(r"extension\s+\**(\d+)", chunk.text)
        for value in found:
            assert value.rstrip(".") in sheet, f"{chunk.chunk_id}: {value}"


def test_only_the_verified_public_numbers_are_phone_numbers(chunks: list[Chunk]) -> None:
    """Extensions are internal. Long digit runs would imply a real phone line or a real ID."""
    verified = {"14416"}  # Tele-MANAS (EXT-02), only in HR-06
    for chunk in chunks:
        for number in re.findall(r"(?<![\w,.-])\+?\d{5,}\b", chunk.text):
            assert number in verified and chunk.document_id == "HR-06", chunk.chunk_id


def test_gap_terms_appear_only_in_scope_notes(chunks: list[Chunk]) -> None:
    for chunk in chunks:
        if chunk.chunk_id.endswith("#purpose-and-scope"):
            continue
        match = GAP_TERMS.search(chunk.text)
        assert match is None, f"{chunk.chunk_id}: {match and match.group()}"


def test_cross_references_name_a_real_document_or_section() -> None:
    documents = load_documents(DOCS)
    titles = {d.metadata.title for d in documents}
    pattern = re.compile(r"(?<!\*)\*([A-Z][^*\n]{5,80})\*(?!\*)")

    for path in DOCS.glob("*/*.md"):
        document = next(d for d in documents if path.name.startswith(d.metadata.document_id + "-"))
        known = titles | {s.heading for s in document.sections}
        for reference in pattern.findall(path.read_text(encoding="utf-8")):
            assert reference in known, f"{document.metadata.document_id}: {reference}"


def test_no_section_is_an_empty_or_duplicate_chunk(chunks: list[Chunk]) -> None:
    hashes = [c.content_hash for c in chunks]

    assert len(set(hashes)) == len(hashes)
    assert min(len(c.text) for c in chunks) >= 100


def test_expansion_labels_name_real_chunks_and_stay_apart_from_the_tuning_set(
    chunks: list[Chunk],
) -> None:
    def load(name: str) -> dict[str, list[dict[str, object]]]:
        return yaml.safe_load((EVALUATION / name).read_text(encoding="utf-8"))

    def normalised(data: dict[str, list[dict[str, object]]]) -> set[str]:
        return {
            re.sub(r"[^a-z0-9]", "", str(item["query"]).lower())
            for items in data.values()
            for item in items
        }

    expansion = load("kb-expansion-set.yaml")
    known = {c.chunk_id for c in chunks}
    for item in expansion["answerable"]:
        assert set(item["relevant"]) <= known, item["id"]  # type: ignore[arg-type]
    assert all("relevant" not in item for item in expansion["gap"])

    # The same check against the held-out set is Phase C validation (test_heldout_validation.py).
    assert len(normalised(expansion) & normalised(load("retrieval-set.yaml"))) == 0


def test_a_compromised_password_is_reported_first_in_both_documents(chunks: list[Chunk]) -> None:
    """Reviews R1 and R14: the order must not depend on which Chunk is retrieved."""
    text = {c.chunk_id: c.text for c in chunks}
    for chunk_id in (
        "IT-01#password-rules",
        "IT-01#faq-how-often-do-i-have-to-change-my-password",
        "IT-05#suspicious-email-or-link",
        "IT-10#if-your-account-may-be-compromised",
    ):
        lowered = text[chunk_id].lower()
        assert lowered.index("security team") < lowered.index("change your password"), chunk_id


def test_the_mfa_rule_is_the_same_wherever_it_is_stated(chunks: list[Chunk]) -> None:
    """Review R2, Owner decision: at the first successful sign-in, not by a fixed day."""
    for chunk in chunks:
        lowered = chunk.text.lower()
        assert "within your first working day" not in lowered, chunk.chunk_id
        assert "within their first working day" not in lowered, chunk.chunk_id
        assert "end of your first working day" not in lowered, chunk.chunk_id
    for chunk_id in (
        "IT-01#setting-up-mfa",
        "ON-01#your-first-day-checklist",
        "ON-02#it-setup-in-your-first-days",
        "ON-04#setting-up-on-your-first-day-in-order",
        "ON-06#what-to-finish-in-your-first-five-working-days",
    ):
        text = next(c.text for c in chunks if c.chunk_id == chunk_id)
        assert "first successful sign-in" in text, chunk_id


def test_external_fact_tags_name_verified_facts() -> None:
    verified = (ROOT / "knowledge-base" / "reference" / "verified-external-facts.md").read_text(
        encoding="utf-8"
    )
    for document in load_documents(DOCS):
        for fact in document.metadata.external_facts:
            assert f"| {fact} |" in verified, f"{document.metadata.document_id}: {fact}"


def test_documents_with_a_changed_policy_record_a_new_version() -> None:
    """Originally approved documents changed by the expansion review are versioned."""
    versions = {d.metadata.document_id: d.metadata.version for d in load_documents(DOCS)}
    for document_id in ("IT-01", "ON-01", "ON-02", "HR-02", "HR-03", "PAY-03"):
        assert versions[document_id] == "1.1", document_id
