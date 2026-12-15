"""Embedders: text -> vector. A query and a document of one project must use the same embedder ``id``."""

from __future__ import annotations

from typing import Protocol

from knowledge_engine.embeddings.fake import FakeEmbedder
from knowledge_engine.embeddings.hashing import HashingEmbedder
from knowledge_engine.embeddings.ollama import OllamaEmbedder


class Embedder(Protocol):
    id: str

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_queries(self, texts: list[str]) -> list[list[float]]: ...


__all__ = ["Embedder", "FakeEmbedder", "HashingEmbedder", "OllamaEmbedder"]
