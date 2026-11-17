"""Resolve citations to approved KB documents without exposing arbitrary local files."""

from pathlib import Path

from smartdesk.conversation import Citation
from smartdesk.kb.documents import KBDocument, parse_document


def read_source(root: Path, citation: Citation) -> KBDocument:
    root = root.resolve()
    path = (root / citation.source_path).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() != ".md":
        raise ValueError("Invalid source path")
    document = parse_document(path, root)
    if (
        document.metadata.document_id != citation.document_id
        or document.metadata.review_status != "approved"
    ):
        raise ValueError("Source is not the cited approved document")
    return document
