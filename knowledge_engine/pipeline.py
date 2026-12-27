"""Ingestion: bytes -> loaded text -> chunks -> vectors -> store. All or nothing: a failure leaves nothing in the store."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass

from common.errors import CADError, ErrorCode
from knowledge_engine.chunking import chunk_document
from knowledge_engine.embeddings import Embedder
from knowledge_engine.loaders import load_document
from knowledge_engine.models import KnowledgeChunk, ProjectScope
from knowledge_engine.vector_store import VectorStore


@dataclass(frozen=True)
class IngestedDocument:
    document_id: str
    kind: str
    sha256: str
    size_bytes: int
    embedder_id: str
    chunks: list[KnowledgeChunk]
    notes: list[str]


def ingest(
    scope: ProjectScope,
    document_id: str,
    name: str,
    data: bytes,
    embedder: Embedder,
    store: VectorStore,
    on_stage: Callable[[str], None] = lambda _name: None,
) -> IngestedDocument:
    """Read, chunk, embed and index one uploaded file for the scope's project.

    Raises ``CADError`` (``INVALID_PARAMETERS`` with a reason, ``CAPABILITY_UNSUPPORTED``, ``LLM_UNAVAILABLE``); on any
    failure after the first write the document's chunks are removed from the store again. ``on_stage`` is called with
    ``read`` and ``index`` before each part (F35) and may raise to stop.
    """
    on_stage("read")
    kind, loaded = load_document(data, name)
    sha = hashlib.sha256(data).hexdigest()
    chunks = chunk_document(document_id, sha, loaded)
    if not chunks:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The file has no readable text.",
            details={"reason": "no_text"},
        )
    on_stage("index")
    vectors = embedder.embed_documents([c.text for c in chunks])
    if len(vectors) != len(chunks):
        raise CADError(
            ErrorCode.LLM_OUTPUT_INVALID,
            "The embedding model gave an unusable answer.",
            details={"reason": "embedder_bad_answer"},
        )
    try:
        store.add(scope.project_id, embedder.id, chunks, vectors)
    except BaseException:
        store.delete_document(scope.project_id, embedder.id, document_id)
        raise
    return IngestedDocument(
        document_id, kind, sha, len(data), embedder.id, chunks, list(loaded.notes)
    )
