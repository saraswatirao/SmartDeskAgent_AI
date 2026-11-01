"""Conversation value types shared by every layer (no dependencies on other SmartDesk modules)."""

from dataclasses import dataclass
from typing import Literal

Role = Literal["employee", "assistant"]


@dataclass(frozen=True)
class Citation:
    """A Knowledge Base section an answer relies on, as shown to the Employee.

    `chunk_id` keeps every Citation traceable to the exact Chunk that was retrieved.
    """

    chunk_id: str
    document_id: str
    title: str
    section: str
    source_path: str


@dataclass(frozen=True)
class Turn:
    """One message in a conversation. Assistant answers carry the Citations they rely on."""

    role: Role
    content: str
    citations: tuple[Citation, ...] = ()
