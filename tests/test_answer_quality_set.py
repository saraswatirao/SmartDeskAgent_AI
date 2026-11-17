"""The single 60-question development set has pinned, source-backed references."""

from pathlib import Path

import yaml

from smartdesk.evaluation.answer_run import approved_cases
from smartdesk.evaluation.guard import reference_file, require_approved
from smartdesk.evaluation.judges import load_references
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.retrieval.index import load_chunks

ROOT = Path(__file__).parents[1]


def test_sixty_unique_questions_have_valid_references_and_evidence():
    path = ROOT / "evaluation/answer-quality-60.yaml"
    for use in ("evaluate", "judge", "publish"):
        require_approved(path, use)
    cases = approved_cases(path)
    refs = load_references(reference_file(path))
    assert len(cases) == len(refs) == 60
    assert len({case.id for case in cases}) == 60
    assert len({case.query.strip().casefold() for case in cases}) == 60
    _, chunks = load_chunks(ROOT / "knowledge-base/documents", ChunkingConfig())
    passages = {c.chunk_id: c.text for c in chunks}
    for case in cases:
        ref = refs[case.id]
        assert ref.status == "approved"
        assert case.relevant <= passages.keys()
        assert set(ref.sources) <= passages.keys()
        if int(case.id[2:]) >= 13:
            assert len(ref.sources) == 1
            assert ref.facts[0] in passages[ref.sources[0]]
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert len(data["gap"]) == 2
    assert any(ref.basis == "partial_only" for ref in refs.values())
