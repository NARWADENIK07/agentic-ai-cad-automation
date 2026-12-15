"""Vector stores. A collection exists per project and embedder id; a query names both and the documents it may see."""

from __future__ import annotations

from collections.abc import Collection
from typing import Protocol

from knowledge_engine.models import KnowledgeChunk
from knowledge_engine.vector_store.chroma import ChromaVectorStore
from knowledge_engine.vector_store.memory import InMemoryVectorStore, StoredHit


class VectorStore(Protocol):
    def add(
        self,
        project_id: str,
        embedder_id: str,
        chunks: list[KnowledgeChunk],
        vectors: list[list[float]],
    ) -> None: ...

    def delete_document(
        self, project_id: str, embedder_id: str, document_id: str
    ) -> None: ...

    def has_document(
        self, project_id: str, embedder_id: str, document_id: str
    ) -> bool: ...

    def query(
        self,
        project_id: str,
        embedder_id: str,
        vector: list[float],
        k: int,
        allowed_document_ids: Collection[str],
    ) -> list[StoredHit]: ...


__all__ = ["ChromaVectorStore", "InMemoryVectorStore", "StoredHit", "VectorStore"]
