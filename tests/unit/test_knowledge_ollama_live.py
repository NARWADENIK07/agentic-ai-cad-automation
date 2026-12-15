"""F26: the gold set through a real nomic-embed-text on a local Ollama server. Skips when the server or model is absent."""

from __future__ import annotations

import pytest

from common.errors import CADError
from knowledge_engine.embeddings import OllamaEmbedder
from knowledge_engine.evaluation import run_gold
from knowledge_engine.vector_store import InMemoryVectorStore
from test_knowledge_gold import load

pytestmark = pytest.mark.ollama


def test_nomic_meets_the_recorded_gold_set_numbers() -> None:
    documents, queries = load()
    try:
        r = run_gold(OllamaEmbedder(), InMemoryVectorStore(), documents, queries)
    except CADError as exc:
        pytest.skip(f"no embedding model available: {exc.message}")
    # Recorded in docs/plan/reports/F26_retrieval.md: top 1 is 8/10, plain 7/7 in the top 3, paraphrase 1/3.
    assert r["top3_plain"] == {"hit": 7, "of": 7}
    assert r["top1"]["hit"] >= 8
    assert r["top3_paraphrase"]["hit"] >= 1
