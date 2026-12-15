"""Retrieval evaluation on a gold set (F26 step 7): top-1 and top-3 recall, ranks, scores and timings for one embedder.

A query is *found* when a returned chunk contains the query's ``expected_phrase`` (so the check does not depend on how a
document was cut). ``negative`` queries have no answer; their top score shows where a hint floor must sit.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

from knowledge_engine.embeddings import Embedder
from knowledge_engine.pipeline import ingest
from knowledge_engine.vector_store import VectorStore

PROJECT = "proj_gold"


@dataclass(frozen=True)
class GoldQuery:
    id: str
    kind: str  # plain | paraphrase | negative
    query: str
    expected_phrase: str | None


class _Scope:
    project_id = PROJECT


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def run_gold(
    embedder: Embedder,
    store: VectorStore,
    documents: dict[str, bytes],
    queries: list[GoldQuery],
    depth: int = 10,
) -> dict[str, Any]:
    """Index ``documents`` (name -> bytes) into ``store`` and score every query. Returns plain JSON-safe numbers."""
    started = time.perf_counter()
    ids: dict[str, str] = {}
    chunk_total = 0
    for n, (name, data) in enumerate(sorted(documents.items()), start=1):
        done = ingest(_Scope(), f"art_gold{n}", name, data, embedder, store)
        ids[done.document_id] = name
        chunk_total += len(done.chunks)
    index_seconds = time.perf_counter() - started
    rows: list[dict[str, Any]] = []
    for q in queries:
        t = time.perf_counter()
        vector = embedder.embed_queries([q.query])[0]
        hits = store.query(PROJECT, embedder.id, vector, depth, set(ids))
        latency = time.perf_counter() - t
        row: dict[str, Any] = {
            "id": q.id,
            "kind": q.kind,
            "query": q.query,
            "latency_ms": round(latency * 1000, 1),
            "top_score": round(hits[0].score, 4) if hits else None,
        }
        if q.expected_phrase is not None:
            phrase = _norm(q.expected_phrase)
            rank = next(
                (
                    i
                    for i, h in enumerate(hits, start=1)
                    if phrase in _norm(h.chunk.text)
                ),
                None,
            )
            expected = hits[rank - 1].score if rank else None
            others = [h.score for i, h in enumerate(hits, start=1) if i != rank]
            row.update(
                rank=rank,
                expected_score=None if expected is None else round(expected, 4),
                best_other_score=round(max(others), 4) if others else None,
            )
        rows.append(row)

    def recall(kind: str | None, at: int) -> dict[str, int]:
        scored = [
            r
            for r in rows
            if r["kind"] != "negative" and (kind is None or r["kind"] == kind)
        ]
        return {
            "hit": sum(1 for r in scored if r["rank"] and r["rank"] <= at),
            "of": len(scored),
        }

    negatives = [
        r["top_score"]
        for r in rows
        if r["kind"] == "negative" and r["top_score"] is not None
    ]
    answered = [
        r["expected_score"] for r in rows if r.get("expected_score") is not None
    ]
    return {
        "embedder": embedder.id,
        "chunks": chunk_total,
        "documents": len(documents),
        "index_seconds": round(index_seconds, 2),
        "top1": recall(None, 1),
        "top3": recall(None, 3),
        "top1_plain": recall("plain", 1),
        "top3_plain": recall("plain", 3),
        "top1_paraphrase": recall("paraphrase", 1),
        "top3_paraphrase": recall("paraphrase", 3),
        "negative_top_score_max": max(negatives) if negatives else None,
        "expected_score_min": min(answered) if answered else None,
        "median_query_ms": sorted(r["latency_ms"] for r in rows)[len(rows) // 2]
        if rows
        else None,
        "queries": rows,
    }
