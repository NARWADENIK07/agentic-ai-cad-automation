"""Project knowledge (F26, ADR D-037): load, chunk, embed, store and retrieve reference text.

Everything here is untrusted-data handling: text from uploaded files is parsed and indexed by code and is never
executed or placed in a model prompt. Third-party packages (``chromadb``, ``python-docx``, ``pypdf``) are optional and
imported lazily. This package imports no web framework, database or CAD library.
"""

from knowledge_engine.models import (
    Citation,
    DocumentFacts,
    KnowledgeChunk,
    LoadedBlock,
    LoadedDocument,
    ProjectScope,
    RetrievalHit,
)

__all__ = [
    "Citation",
    "DocumentFacts",
    "KnowledgeChunk",
    "LoadedBlock",
    "LoadedDocument",
    "ProjectScope",
    "RetrievalHit",
]
