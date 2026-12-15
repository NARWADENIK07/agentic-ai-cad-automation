"""Embeddings from a local Ollama server (``POST /api/embed``).

Document text leaves this process only to the machine it runs on: a non-loopback base URL is refused unless the caller
says ``allow_remote=True`` (project policy decides that, not this module).
"""

from __future__ import annotations

from urllib.parse import urlparse

import httpx

from common.errors import CADError, ErrorCode

_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
BATCH = 32


class OllamaEmbedder:
    def __init__(
        self,
        *,
        model: str = "nomic-embed-text",
        base_url: str = "http://localhost:11434",
        document_prefix: str | None = None,
        query_prefix: str | None = None,
        allow_remote: bool = False,
        timeout_seconds: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not allow_remote and (urlparse(base_url).hostname or "") not in _LOOPBACK:
            raise CADError(
                ErrorCode.PERMISSION_DENIED,
                "Embeddings may only be computed on this machine.",
                details={"reason": "external_transfer_not_allowed"},
            )
        self.id = f"ollama:{model}"
        self.model, self._url, self._timeout, self._transport = (
            model,
            base_url.rstrip("/"),
            timeout_seconds,
            transport,
        )
        nomic = model.startswith(
            "nomic-embed-text"
        )  # this model family expects task prefixes
        self._doc_prefix = (
            document_prefix
            if document_prefix is not None
            else ("search_document: " if nomic else "")
        )
        self._query_prefix = (
            query_prefix
            if query_prefix is not None
            else ("search_query: " if nomic else "")
        )
        self.dimension: int | None = None
        # Similarity below which a clarification hint is not shown. 0.6 comes from the gold-set sweep for nomic-embed-text
        # (docs/plan/reports/F26_retrieval.md); other models are not measured, so they show every passage.
        self.hint_floor = 0.6 if nomic else 0.0

    def _embed(self, texts: list[str], prefix: str) -> list[list[float]]:
        out: list[list[float]] = []
        try:
            with httpx.Client(
                transport=self._transport, timeout=self._timeout
            ) as client:
                for i in range(0, len(texts), BATCH):
                    batch = [prefix + t for t in texts[i : i + BATCH]]
                    res = client.post(
                        f"{self._url}/api/embed",
                        json={"model": self.model, "input": batch},
                    )
                    if res.status_code >= 400:
                        raise CADError(
                            ErrorCode.LLM_UNAVAILABLE,
                            "The embedding model refused the request.",
                            retryable=res.status_code in (429, 500, 502, 503, 504),
                            details={
                                "reason": "embedder_error",
                                "status": res.status_code,
                            },
                        )
                    vectors = res.json().get("embeddings")
                    if (
                        not isinstance(vectors, list)
                        or len(vectors) != len(batch)
                        or not all(isinstance(v, list) and v for v in vectors)
                    ):
                        raise CADError(
                            ErrorCode.LLM_OUTPUT_INVALID,
                            "The embedding model gave an unusable answer.",
                            details={"reason": "embedder_bad_answer"},
                        )
                    out += [[float(x) for x in v] for v in vectors]
        except httpx.HTTPError as exc:
            raise CADError(
                ErrorCode.LLM_UNAVAILABLE,
                "The embedding model could not be reached.",
                retryable=True,
                details={"reason": "embedder_unreachable"},
            ) from exc
        except ValueError as exc:
            raise CADError(
                ErrorCode.LLM_OUTPUT_INVALID,
                "The embedding model gave an unusable answer.",
                details={"reason": "embedder_bad_answer"},
            ) from exc
        if out:
            self.dimension = len(out[0])
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, self._doc_prefix)

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, self._query_prefix)
