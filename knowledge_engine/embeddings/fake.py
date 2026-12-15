"""Scripted embedder for tests: a text maps to the vector registered for it, else a fixed fallback."""

from __future__ import annotations


class FakeEmbedder:
    def __init__(
        self,
        vectors: dict[str, list[float]] | None = None,
        *,
        dimension: int = 4,
        id: str = "fake-v1",
    ) -> None:  # noqa: A002
        self.id, self.dimension = id, dimension
        self.vectors = dict(vectors or {})
        self.calls: list[tuple[str, list[str]]] = []

    def _get(self, text: str) -> list[float]:
        return self.vectors.get(text, [1.0] + [0.0] * (self.dimension - 1))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(("documents", list(texts)))
        return [self._get(t) for t in texts]

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(("queries", list(texts)))
        return [self._get(t) for t in texts]
