"""Retrieval: embed the query, ask the project's collection, keep only hits of active documents, add citations.

The database is the authority on which documents exist. The caller passes ``documents`` (the active documents of the
scope's project); a hit whose document is not in that mapping is dropped even if the index still holds it.
"""

from __future__ import annotations

from collections.abc import Mapping

from common.errors import CADError, ErrorCode
from knowledge_engine.embeddings import Embedder
from knowledge_engine.models import (
    QUOTE_CHARS,
    Citation,
    DocumentFacts,
    ProjectScope,
    RetrievalHit,
)
from knowledge_engine.vector_store import VectorStore

MAX_QUERY_CHARS = 500
MAX_K = 20


def _refuse(reason: str, message: str) -> CADError:
    return CADError(ErrorCode.INVALID_PARAMETERS, message, details={"reason": reason})


class Retriever:
    def __init__(self, embedder: Embedder, store: VectorStore) -> None:
        self.embedder, self.store = embedder, store

    def search(
        self,
        scope: ProjectScope,
        query: str,
        documents: Mapping[str, DocumentFacts],
        *,
        k: int = 5,
        floor: float = 0.0,
    ) -> list[RetrievalHit]:
        """Passages most similar to ``query`` from this project's active ``documents``; best first."""
        query = query.strip()
        if not query:
            raise _refuse("empty_query", "The query is empty.")
        if len(query) > MAX_QUERY_CHARS:
            raise _refuse(
                "query_too_long",
                f"The query is longer than {MAX_QUERY_CHARS} characters.",
            )
        if not 1 <= k <= MAX_K:
            raise _refuse("bad_k", f"k must be between 1 and {MAX_K}.")
        if not documents:
            return []
        vector = self.embedder.embed_queries([query])[0]
        found = self.store.query(
            scope.project_id, self.embedder.id, vector, k, list(documents)
        )
        hits: list[RetrievalHit] = []
        for h in found:
            facts = documents.get(h.chunk.document_id)
            if facts is None or h.score < floor:
                continue
            hits.append(
                RetrievalHit(
                    chunk_id=h.chunk.chunk_id,
                    score=round(h.score, 6),
                    text=h.chunk.text,
                    citation=Citation(
                        document_id=facts.document_id,
                        document_name=facts.name,
                        document_sha256=facts.sha256,
                        chunk_id=h.chunk.chunk_id,
                        page=h.chunk.page,
                        heading_path=h.chunk.heading_path,
                        quote=h.chunk.text[:QUOTE_CHARS],
                    ),
                )
            )
        return hits[:k]
