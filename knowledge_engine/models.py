"""Plain data shapes of the knowledge engine (C20). Lengths of text are characters."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

QUOTE_CHARS = 300


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectScope(Protocol):
    """Anything that names the project being acted in (the backend's ``Scope`` fits)."""

    project_id: str


class LoadedBlock(_Model):
    """A run of text from one place in a source: a page (PDF) or a heading path (Markdown, DOCX)."""

    text: str
    page: int | None = None
    heading_path: list[str] = Field(default_factory=list)


class LoadedDocument(_Model):
    blocks: list[LoadedBlock]
    notes: list[str] = Field(default_factory=list)


class KnowledgeChunk(_Model):
    """One indexed passage. ``char_start`` and ``char_end`` index the document's sections joined by blank lines."""

    chunk_id: str
    document_id: str
    ordinal: int
    text: str
    page: int | None = None
    heading_path: list[str] = Field(default_factory=list)
    char_start: int
    char_end: int


class DocumentFacts(_Model):
    """What a citation needs to know about an active document (read from the database by the caller)."""

    document_id: str
    name: str
    sha256: str


class Citation(_Model):
    document_id: str
    document_name: str
    document_sha256: str
    chunk_id: str
    page: int | None = None
    heading_path: list[str] = Field(default_factory=list)
    quote: str  # a prefix of the chunk text, at most QUOTE_CHARS characters


class RetrievalHit(_Model):
    chunk_id: str
    score: float
    text: str
    citation: Citation
