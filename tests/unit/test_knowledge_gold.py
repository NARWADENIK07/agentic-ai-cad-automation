"""F26 step 7: retrieval on the gold set (synthetic documents in tests/fixtures/knowledge)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from knowledge_engine.embeddings import HashingEmbedder
from knowledge_engine.evaluation import GoldQuery, run_gold
from knowledge_engine.vector_store import InMemoryVectorStore

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "knowledge"


def load() -> tuple[dict[str, bytes], list[GoldQuery]]:
    documents = {
        p.name: p.read_bytes()
        for p in sorted(FIXTURE.iterdir())
        if p.suffix in (".md", ".txt")
    }
    gold = json.loads((FIXTURE / "gold.json").read_text(encoding="utf-8"))
    return documents, [
        GoldQuery(q["id"], q["kind"], q["query"], q["expected_phrase"])
        for q in gold["queries"]
    ]


def test_the_gold_set_is_what_the_report_says_it_is() -> None:
    documents, queries = load()
    assert len(documents) == 3 and len(queries) == 13
    assert [q.kind for q in queries].count("plain") == 7 and [
        q.kind for q in queries
    ].count("negative") == 3
    result = run_gold(HashingEmbedder(), InMemoryVectorStore(), documents, queries)
    assert 12 <= result["chunks"] <= 18
    for q in (
        queries
    ):  # every expected phrase exists in exactly one chunk, so "found" is unambiguous
        if q.expected_phrase:
            assert (
                sum(
                    q.expected_phrase.lower() in d.decode().lower()
                    for d in documents.values()
                )
                == 1
            ), q.id


def hashing_result():
    documents, queries = load()
    return run_gold(HashingEmbedder(), InMemoryVectorStore(), documents, queries)


def test_hashing_finds_every_plain_question_in_the_top_three_and_is_honest_about_paraphrases() -> (
    None
):
    """Recorded numbers (docs/plan/reports/F26_retrieval.md): plain 7/7 in the top 3, paraphrase 1/3, top 1 is 5/10.

    These are floors at the measured values, so a change that makes retrieval worse fails here and a better result never
    does. The report records that a lexical embedder finds only 1 of 3 paraphrases; no test claims more.
    """
    r = hashing_result()
    assert r["top3_plain"] == {"hit": 7, "of": 7}
    assert r["top1"]["hit"] >= 5 and r["top3"]["hit"] >= 8
    assert r["top3_paraphrase"]["hit"] >= 1


def test_a_shared_hash_bucket_cannot_erase_a_word() -> None:
    """Regression: signed hashing at 512 buckets let 'anodizing' and 'take' cancel to zero (found by this gold set)."""
    e = HashingEmbedder()
    query, with_word, without = (
        e.embed_queries(["how long does anodizing take"])[0],
        *e.embed_documents(
            [
                "Anodizing is done in the outside shop and parts return on Friday.",
                "Bead blasting gives a matte surface.",
            ]
        ),
    )
    dot = lambda a, b: sum(x * y for x, y in zip(a, b, strict=True))  # noqa: E731
    assert (
        dot(query, with_word) > dot(query, without) > -0.5
        and dot(query, with_word) > 0.05
    )


def test_negative_questions_score_low_for_hashing() -> None:
    r = hashing_result()
    assert (
        r["negative_top_score_max"]
        < 0.2
        <= max(q["top_score"] for q in r["queries"] if q["kind"] == "plain")
    )


def test_chroma_gives_the_same_gold_ranking_as_the_in_memory_store(
    tmp_path: Path,
) -> None:
    pytest.importorskip("chromadb")
    from knowledge_engine.vector_store import ChromaVectorStore

    documents, queries = load()
    memory = run_gold(HashingEmbedder(), InMemoryVectorStore(), documents, queries)
    chroma = run_gold(
        HashingEmbedder(), ChromaVectorStore(tmp_path / "index"), documents, queries
    )
    assert [q.get("rank") for q in chroma["queries"]] == [
        q.get("rank") for q in memory["queries"]
    ]


def test_embedder_hint_floors_come_from_the_measurement() -> None:
    from knowledge_engine.embeddings import OllamaEmbedder

    assert HashingEmbedder().hint_floor == 0.2
    assert (
        OllamaEmbedder().hint_floor == 0.6
    )  # nomic-embed-text, from the sweep in the report
    assert (
        OllamaEmbedder(model="some-other-model").hint_floor == 0.0
    )  # not measured: nothing is hidden by a guess
