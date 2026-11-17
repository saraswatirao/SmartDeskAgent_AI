"""Phase C held-out validation: the checks that need the frozen held-out questions (D-30).

These tests read `evaluation/heldout-set.yaml`, so they are skipped in routine runs. They run only
when the Owner authorises a Phase C validation:

    SMARTDESK_HELDOUT_VALIDATION=1 uv run pytest -m heldout_validation

They hold the semantic checks that used to sit in six routine tests (2026-11-05 refactor):

- the held-out set loads with its expected shape (`test_eval_answers`);
- its labels name real Chunks (`test_evaluation_sets`);
- it shares no question with the tuning set, and no ID across both sets (`test_evaluation_sets`);
- it shares no question with the expansion set (`test_kb_integrity`);
- the reference facts share no ID with it (`test_eval_references`).

The routine halves of those tests still run on the tuning, expansion and reference files. Every
check starts by confirming the frozen checksum, and failures report counts only, so a failure can
never print a held-out question or ID.
"""

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
import yaml

from smartdesk.evaluation.guard import FROZEN_SHA256, text_sha256
from smartdesk.evaluation.judges import load_references
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.retrieval.index import load_chunks
from smartdesk.tools.eval_answers import load_cases

pytestmark = pytest.mark.heldout_validation

ROOT = Path(__file__).parent.parent
EVALUATION = ROOT / "evaluation"
HELDOUT = EVALUATION / "heldout-set.yaml"
TUNING = EVALUATION / "retrieval-set.yaml"
EXPANSION = EVALUATION / "kb-expansion-set.yaml"
REFERENCES = EVALUATION / "reference-facts.yaml"

Items = list[dict[str, Any]]


def _items(path: Path) -> Items:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [item for key, group in data.items() if key != "meta" for item in group]


def _questions(items: Iterable[dict[str, Any]]) -> set[str]:
    return {re.sub(r"[^a-z0-9]", "", str(item["query"]).lower()) for item in items}


def _labels(items: Iterable[dict[str, Any]]) -> set[str]:
    found: set[str] = set()
    for item in items:
        found.update(item.get("relevant", []))
        for part in item.get("parts", []):
            found.update(part)
    return found


@pytest.fixture(scope="module")
def heldout() -> Items:
    assert text_sha256(HELDOUT) == FROZEN_SHA256, "the held-out set changed; it is frozen"
    return _items(HELDOUT)


def test_the_heldout_set_loads_with_its_expected_shape(heldout: Items) -> None:
    cases = load_cases(HELDOUT)

    assert len(cases) == len(heldout) == 60
    assert sum(len(c.parts) != 2 for c in cases if c.group == "mixed") == 0
    assert sum(c.parts != () for c in cases if c.group == "gap") == 0


def test_every_heldout_label_names_a_real_chunk(heldout: Items) -> None:
    _, chunks = load_chunks(ROOT / "knowledge-base" / "documents", ChunkingConfig())

    assert len(_labels(heldout) - {c.chunk_id for c in chunks}) == 0


def test_no_question_is_shared_with_the_tuning_or_expansion_sets(heldout: Items) -> None:
    for other in (TUNING, EXPANSION):
        assert len(_questions(heldout) & _questions(_items(other))) == 0, other.name


def test_question_ids_are_unique_across_the_tuning_and_heldout_sets(heldout: Items) -> None:
    ids = [str(item["id"]) for item in (*_items(TUNING), *heldout)]

    assert len(ids) - len(set(ids)) == 0


def test_the_reference_facts_share_no_id_with_the_heldout_set(heldout: Items) -> None:
    ids = {str(item["id"]) for item in heldout}

    assert len(ids & set(load_references(REFERENCES))) == 0
