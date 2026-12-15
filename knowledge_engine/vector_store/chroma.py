"""ChromaDB store (optional package ``chromadb``): one persistent collection per project and embedder id.

Isolation has three layers (ADR D-037): the collection name, a ``project_id`` filter on every query, and the caller's
list of allowed document ids. The index is a cache; the database decides which documents exist.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection
from pathlib import Path
from typing import Any

from common.errors import CADError, ErrorCode
from knowledge_engine.models import KnowledgeChunk
from knowledge_engine.vector_store.memory import StoredHit


def collection_name(project_id: str, embedder_id: str) -> str:
    """A Chroma-valid name (3-512 characters of ``[A-Za-z0-9._-]``, alphanumeric ends) unique per pair."""
    base = (
        re.sub(r"[^A-Za-z0-9._-]", "-", f"kn_{project_id}_{embedder_id}")[:150].strip(
            "-._"
        )
        or "kn"
    )
    return f"{base}_{hashlib.sha256(f'{project_id}|{embedder_id}'.encode()).hexdigest()[:10]}"


class ChromaVectorStore:
    def __init__(self, path: Path) -> None:
        try:
            import chromadb
            from chromadb.config import Settings
        except ImportError as exc:
            raise CADError(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                "Project knowledge needs the optional package chromadb.",
                details={"reason": "knowledge_packages_missing", "package": "chromadb"},
            ) from exc
        path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=str(path), settings=Settings(anonymized_telemetry=False)
        )

    def _collection(self, project_id: str, embedder_id: str, create: bool) -> Any:
        name = collection_name(project_id, embedder_id)
        if create:
            return self._client.get_or_create_collection(
                name, metadata={"hnsw:space": "cosine"}
            )
        try:
            return self._client.get_collection(name)
        except Exception:  # noqa: BLE001 - chromadb raises its own NotFound types; absence is an empty result
            return None

    def add(
        self,
        project_id: str,
        embedder_id: str,
        chunks: list[KnowledgeChunk],
        vectors: list[list[float]],
    ) -> None:
        if not chunks:
            return
        col = self._collection(project_id, embedder_id, True)
        col.add(
            ids=[f"{c.document_id}:{c.chunk_id}" for c in chunks],
            embeddings=vectors,
            documents=[c.text for c in chunks],
            metadatas=[
                {
                    "project_id": project_id,
                    "document_id": c.document_id,
                    "chunk_id": c.chunk_id,
                    "ordinal": c.ordinal,
                    "page": -1 if c.page is None else c.page,
                    "heading_path": json.dumps(c.heading_path),
                    "char_start": c.char_start,
                    "char_end": c.char_end,
                }
                for c in chunks
            ],
        )

    def delete_document(
        self, project_id: str, embedder_id: str, document_id: str
    ) -> None:
        col = self._collection(project_id, embedder_id, False)
        if col is not None:
            col.delete(
                where={
                    "$and": [{"project_id": project_id}, {"document_id": document_id}]
                }
            )

    def has_document(self, project_id: str, embedder_id: str, document_id: str) -> bool:
        col = self._collection(project_id, embedder_id, False)
        if col is None:
            return False
        found = col.get(
            where={"$and": [{"project_id": project_id}, {"document_id": document_id}]},
            limit=1,
            include=[],
        )
        return bool(found["ids"])

    def query(
        self,
        project_id: str,
        embedder_id: str,
        vector: list[float],
        k: int,
        allowed_document_ids: Collection[str],
    ) -> list[StoredHit]:
        allowed = sorted(set(allowed_document_ids))
        col = self._collection(project_id, embedder_id, False)
        if col is None or not allowed:
            return []
        res = col.query(
            query_embeddings=[vector],
            n_results=max(1, min(k, col.count() or 1)),
            where={
                "$and": [{"project_id": project_id}, {"document_id": {"$in": allowed}}]
            },
        )
        hits: list[StoredHit] = []
        for text, meta, dist in zip(
            res["documents"][0], res["metadatas"][0], res["distances"][0], strict=True
        ):
            page = int(meta["page"])
            hits.append(
                StoredHit(
                    KnowledgeChunk(
                        chunk_id=meta["chunk_id"],
                        document_id=meta["document_id"],
                        ordinal=int(meta["ordinal"]),
                        text=text,
                        page=None if page < 0 else page,
                        heading_path=json.loads(meta["heading_path"]),
                        char_start=int(meta["char_start"]),
                        char_end=int(meta["char_end"]),
                    ),
                    1.0 - float(dist),
                )
            )
        return hits
