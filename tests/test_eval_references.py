"""The draft reference facts are grounded in the Knowledge Base and keep off the held-out set."""

import re
from pathlib import Path

import yaml

from smartdesk.evaluation.judges import load_reference_version, load_references
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.retrieval.index import load_chunks
from smartdesk.tools.eval_answers import load_cases

ROOT = Path(__file__).parent.parent
REFERENCES = ROOT / "evaluation" / "reference-facts.yaml"
SETS = (ROOT / "evaluation" / "retrieval-set.yaml", ROOT / "evaluation" / "kb-expansion-set.yaml")


def test_every_tuning_and_expansion_question_has_a_reference() -> None:
    references = load_references(REFERENCES)
    cases = [case for path in SETS for case in load_cases(path)]

    assert {c.id for c in cases} == set(references)
    for case in cases:
        reference = references[case.id]
        if case.group == "gap":
            assert reference.must_not_assert, case.id
        else:
            assert reference.facts and reference.sources, case.id


def test_every_number_in_a_fact_appears_in_its_source_chunks() -> None:
    _, chunks = load_chunks(ROOT / "knowledge-base" / "documents", ChunkingConfig())
    text = {c.chunk_id: c.text for c in chunks}

    for case_id, reference in load_references(REFERENCES).items():
        assert set(reference.sources) <= set(text), case_id
        evidence = "\n".join(text[source] for source in reference.sources)
        for fact in (*reference.facts, *reference.supplementary):
            for number in re.findall(r"\d[\d,:.-]*\d|\d", fact):
                assert number in evidence, f"{case_id}: {number}"


def test_the_references_cover_only_their_declared_sets() -> None:
    """Every entry is a tuning or expansion question, as `meta.scope` says, so none can be a
    held-out question. The direct check against held-out IDs is Phase C validation
    (test_heldout_validation.py)."""
    meta = yaml.safe_load(REFERENCES.read_text(encoding="utf-8"))["meta"]
    declared = {c.id for name in meta["scope"] for c in load_cases(ROOT / "evaluation" / name)}

    assert set(meta["scope"]) == {path.name for path in SETS}
    assert set(load_references(REFERENCES)) <= declared


def test_the_file_is_versioned_and_documents_its_current_version() -> None:
    meta = yaml.safe_load(REFERENCES.read_text(encoding="utf-8"))["meta"]

    assert load_reference_version(REFERENCES) == meta["version"]
    assert meta["changelog"][-1]["version"] == meta["version"]
    assert meta["status"] in ("draft", "approved")


def test_the_owner_decisions_on_each_basis_are_kept() -> None:
    references = load_references(REFERENCES)
    by_basis = {
        basis: {c for c, r in references.items() if r.basis == basis}
        for basis in ("rule_based", "partial_only")
    }

    assert by_basis["rule_based"] == {"T-M02", "K-HR02", "K-PY06"}
    assert by_basis["partial_only"] == {"X-10"}
    assert references["X-10"].full_credit_requires
    for case_id in by_basis["rule_based"]:
        assert references[case_id].must_not_assert, case_id


def test_gaps_with_covered_facts_are_still_gaps() -> None:
    references = load_references(REFERENCES)

    for case_id in ("HR-G01", "HR-G02", "HR-G04", "PAY-G01", "IT-G03", "K-G06"):
        assert references[case_id].facts, case_id
        assert references[case_id].basis == "gap", case_id
        assert references[case_id].must_not_assert, case_id


PILOT = ROOT / "evaluation" / "pilot-set.yaml"


def test_exactly_the_pilot_entries_are_approved() -> None:
    references = load_references(REFERENCES)
    approved = {c for c, r in references.items() if r.status == "approved"}

    assert approved == {c.id for c in load_cases(PILOT)}


def test_the_owner_decisions_on_the_pilot_references_are_kept() -> None:
    """D-31, 2026-11-05: flags A, B, D and F of the pilot reference-fact review."""
    references = load_references(REFERENCES)
    by_id = {c.id: c for c in load_cases(PILOT)}

    # A: IT-07 is an alternative authoritative source and citation for IT-Q05.
    assert "IT-07#temporary-access-codes" in references["IT-Q05"].sources
    assert "IT-07#temporary-access-codes" in by_id["IT-Q05"].relevant
    # B: the disconnection causes are required; reconnecting is supplementary.
    assert len(references["K-IT01"].facts) == 1 and "30 minutes" in references["K-IT01"].facts[0]
    assert references["K-IT01"].supplementary == ("Connect again and approve the MFA request.",)
    # D: an answer without arrival, reception and badge is correct but incomplete: partial.
    assert references["ON-Q01"].basis == "direct"
    requirement = references["ON-Q01"].full_credit_requires or ""
    assert all(word in requirement for word in ("09:30", "reception", "ID badge"))
    # F: the gaps record what the Knowledge Base doesn't establish, from its own scope notes.
    assert references["K-G01"].sources == ("IT-08#purpose-and-scope",)
    assert references["K-G07"].sources == ("HR-09#purpose-and-scope",)
    for case_id in ("K-G01", "K-G07"):
        assert references[case_id].basis == "gap" and references[case_id].must_not_assert


def test_gap_scope_facts_quote_the_knowledge_base_scope_notes() -> None:
    _, chunks = load_chunks(ROOT / "knowledge-base" / "documents", ChunkingConfig())
    text = {c.chunk_id: c.text for c in chunks}

    assert "does not cover external monitors or displays" in text["IT-08#purpose-and-scope"]
    assert "does not cover working from outside India" in text["HR-09#purpose-and-scope"]
