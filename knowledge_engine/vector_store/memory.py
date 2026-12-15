"""In-memory store (pure Python cosine). For tests and the no-extras mode; nothing is persisted."""

from __future__ import annotations

import math
from collections.abc import Collection
from dataclasses import dataclass

from knowledge_engine.models import KnowledgeChunk


@dataclass(frozen=True)
class StoredHit:
    chunk: KnowledgeChunk
    score: float  # cosine similarity, higher is closer


def _cosine(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    if not na or not nb or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


class InMemoryVectorStore:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, str], list[tuple[KnowledgeChunk, list[float]]]] = {}

    def add(
        self,
        project_id: str,
        embedder_id: str,
        chunks: list[KnowledgeChunk],
        vectors: list[list[float]],
    ) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("one vector per chunk")
        self._rows.setdefault((project_id, embedder_id), []).extend(
            zip(chunks, vectors, strict=True)
        )

    def delete_document(
        self, project_id: str, embedder_id: str, document_id: str
    ) -> None:
        key = (project_id, embedder_id)
        if key in self._rows:
            self._rows[key] = [
                r for r in self._rows[key] if r[0].document_id != document_id
            ]

    def has_document(self, project_id: str, embedder_id: str, document_id: str) -> bool:
        return any(
            c.document_id == document_id
            for c, _ in self._rows.get((project_id, embedder_id), [])
        )

    def query(
        self,
        project_id: str,
        embedder_id: str,
        vector: list[float],
        k: int,
        allowed_document_ids: Collection[str],
    ) -> list[StoredHit]:
        allowed = set(allowed_document_ids)
        scored = [
            StoredHit(c, _cosine(vector, v))
            for c, v in self._rows.get((project_id, embedder_id), [])
            if c.document_id in allowed
        ]
        scored.sort(key=lambda h: (-h.score, h.chunk.document_id, h.chunk.ordinal))
        return scored[:k]
