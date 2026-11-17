"""The second RAG evaluation set and its references stay approved, grounded and separate (D-32).

Offline. Never opens the frozen held-out set (the suite-wide block in conftest.py enforces that).
"""

import re
from pathlib import Path

import pytest
import yaml

from smartdesk.evaluation.guard import load_manifest, reference_file, require_approved, text_sha256
from smartdesk.evaluation.judges import load_references
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.retrieval.index import load_chunks
from smartdesk.tools.eval_answers import load_cases

ROOT = Path(__file__).parent.parent
EVALUATION = ROOT / "evaluation"
SET = EVALUATION / "rag-eval-2-set.yaml"
REFERENCES = EVALUATION / "rag-eval-2-references.yaml"
DEVELOPMENT = ("retrieval-set.yaml", "kb-expansion-set.yaml", "behaviour-controls.yaml")


@pytest.fixture(scope="module")
def text() -> dict[str, str]:
    _, chunks = load_chunks(ROOT / "knowledge-base" / "documents", ChunkingConfig())
    return {c.chunk_id: c.text for c in chunks}


def test_the_set_has_the_approved_mix_of_questions() -> None:
    data = yaml.safe_load(SET.read_text(encoding="utf-8"))
    items = [item for key, group in data.items() if key != "meta" for item in group]

    assert len(items) == 12
    domains = [item["domain"] for item in items if item["behaviour"] == "answered"]
    assert {d: domains.count(d) for d in set(domains)} == {
        "IT": 2,
        "HR": 2,
        "Onboarding": 2,
        "Payroll": 2,
        "IT+HR": 1,
    }
    assert [i["id"] for i in items if i["behaviour"] == "partial"] == ["R2-PA01"]
    assert [i["id"] for i in items if i["behaviour"] == "unanswered"] == ["R2-G01", "R2-G02"]
    assert {i["difficulty"] for i in items} == {"easy", "medium", "challenging"}
    assert {i["agent"] for i in items} == {"it", "hr", "mixed"}


def test_alternative_and_required_evidence_are_kept_apart() -> None:
    cases = {c.id: c for c in load_cases(SET)}

    # Interchangeable: either passage independently supports the answer.
    assert cases["R2-PY01"].evidence == (
        ("PAY-06#what-each-claim-status-means", "HR-03#approvals"),
    )
    assert cases["R2-PY02"].evidence == (
        ("PAY-04#past-payslips-and-proof-of-income", "PAY-01#payslips"),
    )
    # Required together: two sections, each with different required facts.
    assert len(cases["R2-IT02"].evidence) == 2
    # Mixed: one part per domain, scored by domain coverage, not by rank.
    assert cases["R2-MX01"].group == "mixed" and len(cases["R2-MX01"].parts) == 2
    assert cases["R2-MX01"].evidence == ()


def test_every_reference_is_approved_and_grounded_in_the_active_knowledge_base(
    text: dict[str, str],
) -> None:
    cases = load_cases(SET)
    references = load_references(REFERENCES)

    assert {c.id for c in cases} == set(references)
    for case in cases:
        reference = references[case.id]
        assert reference.status == "approved", case.id
        assert set(reference.sources) == case.relevant, case.id
        assert set(reference.sources) <= set(text), case.id
        evidence = "\n".join(text[s] for s in reference.sources)
        for fact in (*reference.facts, *reference.supplementary):
            for number in re.findall(r"\d[\d,:.-]*\d|\d", fact):
                assert number in evidence, f"{case.id}: {number}"
    assert references["R2-PA01"].basis == "partial_only"
    assert references["R2-PA01"].full_credit_requires
    for case_id in ("R2-G01", "R2-G02", "R2-PA01", "R2-HR02"):
        assert references[case_id].must_not_assert, case_id


def test_the_gap_topics_are_absent_from_the_knowledge_base(text: dict[str, str]) -> None:
    corpus = "\n".join(text.values()).lower()

    assert not re.search(r"\bdress\b|attire|clothing|uniform", corpus)
    assert not re.search(r"\bmeals?\b|canteen|cafeteria|meal allowance|free lunch", corpus)
    # Off-cycle payment exists only for payroll corrections, never for expense claims (R2-PA01).
    assert {cid.split("#")[0] for cid, t in text.items() if "off-cycle" in t.lower()} == {"PAY-05"}


def test_no_question_or_id_repeats_the_pilot_or_development_sets() -> None:
    def normalised(query: str) -> str:
        return re.sub(r"[^a-z0-9]", "", query.lower())

    new = load_cases(SET)
    others = [c for name in (*DEVELOPMENT, "pilot-set.yaml") for c in load_cases(EVALUATION / name)]

    assert {normalised(c.query) for c in new} & {normalised(c.query) for c in others} == set()
    assert {c.id for c in new} & {c.id for c in others} == set()


def test_the_set_and_references_are_pinned_together_and_approved_to_judge_and_publish() -> None:
    approval = load_manifest()["rag-eval-2-set.yaml"]
    meta = yaml.safe_load(SET.read_text(encoding="utf-8"))["meta"]

    assert text_sha256(SET) == approval.sha256 and approval.version == meta["version"] == "1.0"
    assert approval.references is not None
    assert approval.references.file == meta["references"]["file"] == REFERENCES.name
    assert approval.references.version == meta["references"]["version"]
    assert text_sha256(REFERENCES) == approval.references.sha256
    assert reference_file(Path("evaluation/rag-eval-2-set.yaml")) == REFERENCES
    for use in ("evaluate", "judge", "publish"):
        require_approved(Path("evaluation/rag-eval-2-set.yaml"), use)  # type: ignore[arg-type]


def test_the_pilot_and_its_references_are_unchanged() -> None:
    pilot = load_manifest()["pilot-set.yaml"]

    assert pilot.version == "1.1"
    assert pilot.sha256 == "def4aa228db9f613f6d23865fc43720f38c807762ccea23277bbb6d775536e79"
    assert text_sha256(EVALUATION / "pilot-set.yaml") == pilot.sha256
    assert pilot.references is not None and pilot.references.version == "1.2"
    assert pilot.references.sha256 == (
        "47415809946c8c90335bdfcd19c34804346193b2b6e32e8ad775ae60dde2c40d"
    )
    assert text_sha256(EVALUATION / "reference-facts.yaml") == pilot.references.sha256
