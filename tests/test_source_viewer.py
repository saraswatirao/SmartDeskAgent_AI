from pathlib import Path

import pytest

from smartdesk.conversation import Citation
from smartdesk.ui.source_viewer import read_source

ROOT = Path(__file__).parents[1] / "knowledge-base" / "documents"


def citation(path: str, document_id: str = "IT-02") -> Citation:
    return Citation(
        "IT-02#installing-novaconnect", document_id, "VPN", "Installing NovaConnect", path
    )


def test_reads_full_approved_source_without_front_matter() -> None:
    document = read_source(ROOT, citation("it-support/IT-02-vpn-remote-access.md"))
    assert document.metadata.title == "VPN and Remote Access"
    assert len(document.sections) > 1
    assert any("Windows" in section.body for section in document.sections)


@pytest.mark.parametrize("path", ["../../.env", "../reference/company-fact-sheet.yaml"])
def test_source_cannot_escape_the_document_root(path: str) -> None:
    with pytest.raises(ValueError):
        read_source(ROOT, citation(path))


def test_source_must_match_the_cited_document() -> None:
    with pytest.raises(ValueError):
        read_source(ROOT, citation("it-support/IT-02-vpn-remote-access.md", "HR-01"))
