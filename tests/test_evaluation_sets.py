"""The evaluation sets stay valid, and the held-out set stays frozen (ticket 32; D-30).

Routine tests never read the held-out questions. The checksum test reads only the file's bytes;
its label, overlap and ID checks are Phase C validation (test_heldout_validation.py).
"""

import hashlib
import re
from pathlib import Path

import pytest
import yaml

from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.retrieval.index import load_chunks

ROOT = Path(__file__).parent.parent
HELDOUT = ROOT / "evaluation" / "heldout-set.yaml"
TUNING = ROOT / "evaluation" / "retrieval-set.yaml"
EXPANSION = ROOT / "evaluation" / "kb-expansion-set.yaml"
FROZEN_SHA256 = "2b252203da43775b6469f16fdbd80ff9c2b55b2f67e7eaa778d4a12194486afb"


def load(path: Path) -> dict[str, list[dict[str, object]]]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def references(data: dict[str, list[dict[str, object]]]) -> set[str]:
    found: set[str] = set()
    for items in data.values():
        for item in items:
            found.update(item.get("relevant", []))  # type: ignore[arg-type]
            for part in item.get("parts", []):  # type: ignore[union-attr]
                found.update(part)
    return found


@pytest.mark.heldout_checksum
def test_the_heldout_set_is_frozen() -> None:
    content = HELDOUT.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(content).hexdigest() == FROZEN_SHA256, (
        "evaluation/heldout-set.yaml changed. It is frozen: create a new, dated set instead."
    )


def test_every_tuning_label_names_a_real_chunk() -> None:
    _, chunks = load_chunks(ROOT / "knowledge-base" / "documents", ChunkingConfig())

    assert references(load(TUNING)) - {c.chunk_id for c in chunks} == set()


def test_no_question_is_shared_between_the_tuning_and_expansion_sets() -> None:
    def normalised(data: dict[str, list[dict[str, object]]]) -> set[str]:
        return {
            re.sub(r"[^a-z0-9]", "", str(item["query"]).lower())
            for items in data.values()
            for item in items
        }

    assert normalised(load(TUNING)) & normalised(load(EXPANSION)) == set()


def test_question_ids_are_unique_across_the_tuning_and_expansion_sets() -> None:
    ids = [
        item["id"]
        for path in (TUNING, EXPANSION)
        for items in load(path).values()
        for item in items
    ]

    assert len(ids) == len(set(ids))
