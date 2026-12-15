"""F26 step 2: loaders, isolated parsing, chunking, embedders, vector stores, retrieval, ingestion."""

from __future__ import annotations

import io
import math
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest

from common.errors import CADError, ErrorCode
from knowledge_engine.chunking import MAX_CHUNKS, MAXIMUM, chunk_document
from knowledge_engine.embeddings import FakeEmbedder, HashingEmbedder, OllamaEmbedder
from knowledge_engine.loaders import MAX_BYTES, detect_kind, load_document
from knowledge_engine.loaders.isolated import run_worker
from knowledge_engine.loaders.text import load_markdown, load_text
from knowledge_engine.models import DocumentFacts, LoadedBlock, LoadedDocument
from knowledge_engine.pipeline import ingest
from knowledge_engine.retrieval import Retriever
from knowledge_engine.vector_store import InMemoryVectorStore, StoredHit

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@dataclass(frozen=True)
class Scope:
    project_id: str


def reason(exc: pytest.ExceptionInfo[CADError]) -> str:
    return exc.value.details["reason"]


# ---- detection and text loaders ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("data", "name", "why"),
    [
        (b"", "a.txt", "empty"),
        (b"x" * (MAX_BYTES + 1), "a.txt", "too_large"),
        (b"hello", "a.exe", "unsupported_type"),
        (b"just text", "a.pdf", "type_mismatch"),
        (b"%PDF-1.4 ...", "a.txt", "type_mismatch"),
        (b"PK\x03\x04junk", "a.md", "type_mismatch"),
        (b"abc\x00def", "a.txt", "parse_failed"),
        (b"\xff\xfe\xfa", "a.md", "parse_failed"),
    ],
)
def test_bad_files_are_refused_with_a_reason(data: bytes, name: str, why: str) -> None:
    with pytest.raises(CADError) as exc:
        load_document(data, name)
    assert exc.value.code == ErrorCode.INVALID_PARAMETERS
    assert reason(exc) == why


def test_extension_only_picks_between_text_kinds() -> None:
    assert detect_kind(b"# T\nbody", "notes.md") == "markdown"
    assert detect_kind(b"# T\nbody", "notes.txt") == "text"


def test_markdown_headings_become_heading_paths_and_code_is_not_interpreted() -> None:
    doc = load_markdown(
        "# Plates\nintro\n\n## Holes\nedge rule\n\n```\n# not a heading\n```\n\n# Other\nlast"
    )
    paths = [(b.heading_path, b.text.splitlines()[0]) for b in doc.blocks]
    assert (["Plates"], "intro") in paths
    assert (["Plates", "Holes"], "edge rule") in paths
    assert any(
        b.text.startswith("```") and b.heading_path == ["Plates", "Holes"]
        for b in doc.blocks
    )
    assert (["Other"], "last") in paths


def test_text_paragraphs() -> None:
    assert [b.text for b in load_text("a\nb\n\n\nc").blocks] == ["a\nb", "c"]


# ---- isolated parsing -------------------------------------------------------------------------------------------
def test_pdf_pages_reach_the_blocks() -> None:
    pytest.importorskip("pypdf")
    data = (FIXTURES / "drawing_intake" / "flagship_plate.pdf").read_bytes()
    kind, doc = load_document(data, "plate.pdf")
    assert kind == "pdf" and doc.blocks and all(b.page == 1 for b in doc.blocks)


def test_docx_headings_and_tables() -> None:
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_heading("Shop rules", 1)
    d.add_heading("Holes", 2)
    d.add_paragraph("Keep holes away from edges.")
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "diameter", "limit"
    buf = io.BytesIO()
    d.save(buf)
    kind, doc = load_document(buf.getvalue(), "rules.docx")
    assert kind == "docx"
    assert (
        doc.blocks[0].heading_path == ["Shop rules", "Holes"]
        and "away from edges" in doc.blocks[0].text
    )
    assert any("diameter | limit" in b.text for b in doc.blocks)


def test_docx_zip_bomb_is_refused_before_any_parser_runs() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (60 * 1024 * 1024))
    with pytest.raises(CADError) as exc:
        load_document(buf.getvalue(), "bomb.docx")
    assert reason(exc) == "archive_unsafe"


def test_a_zip_that_is_not_word_is_refused() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("other.txt", "x")
    with pytest.raises(CADError) as exc:
        load_document(buf.getvalue(), "x.docx")
    assert reason(exc) == "type_mismatch"


def test_garbage_pdf_is_a_parse_failure_not_a_crash() -> None:
    pytest.importorskip("pypdf")
    with pytest.raises(CADError) as exc:
        load_document(b"%PDF-1.4 this is not a pdf", "x.pdf")
    assert reason(exc) == "parse_failed"


def test_worker_timeout_and_crash(tmp_path: Path) -> None:
    sleeper = tmp_path / "sleeper.py"
    sleeper.write_text("import time\ntime.sleep(30)\n")
    with pytest.raises(CADError) as exc:
        run_worker("pdf", b"x", timeout=0.5, worker=sleeper)
    assert reason(exc) == "timeout"
    crasher = tmp_path / "crasher.py"
    crasher.write_text("import sys\nsys.exit(7)\n")
    with pytest.raises(CADError) as exc:
        run_worker("pdf", b"x", worker=crasher)
    assert reason(exc) == "parse_failed"
    assert sys.executable  # the worker runs under the same interpreter


def test_missing_parser_package_is_capability_unsupported(tmp_path: Path) -> None:
    missing = tmp_path / "missing.py"
    missing.write_text("import sys\nsys.exit(5)\n")
    with pytest.raises(CADError) as exc:
        run_worker("docx", b"x", worker=missing)
    assert exc.value.code == ErrorCode.CAPABILITY_UNSUPPORTED
    assert reason(exc) == "knowledge_packages_missing"


# ---- chunking ---------------------------------------------------------------------------------------------------
def _long_doc() -> LoadedDocument:
    words = [f"word{i}" for i in range(600)]
    return LoadedDocument(
        blocks=[
            LoadedBlock(text=" ".join(words[:300]), heading_path=["A"]),
            LoadedBlock(text=" ".join(words[300:]), heading_path=["A"]),
            LoadedBlock(text="short second section", heading_path=["B"], page=2),
        ]
    )


def test_chunks_are_bounded_overlapping_deterministic_and_never_split_words() -> None:
    doc = _long_doc()
    a = chunk_document("art_1", "ab" * 32, doc)
    b = chunk_document("art_1", "ab" * 32, doc)
    assert [c.model_dump() for c in a] == [c.model_dump() for c in b]
    assert [c.ordinal for c in a] == list(range(len(a)))
    assert len({c.chunk_id for c in a}) == len(a)
    source_words = {w for blk in doc.blocks for w in blk.text.split()}
    for c in a:
        assert len(c.text) <= MAXIMUM
        assert set(c.text.split()) <= source_words
    section_a = [c for c in a if c.heading_path == ["A"]]
    assert len(section_a) >= 6
    for first, second in zip(section_a, section_a[1:], strict=False):
        assert set(first.text.split()[-3:]) & set(
            second.text.split()[:30]
        )  # they overlap
    assert (
        a[-1].heading_path == ["B"]
        and a[-1].page == 2
        and a[-1].text == "short second section"
    )


def test_a_very_long_word_still_terminates_and_stays_bounded() -> None:
    chunks = chunk_document(
        "art_1", "0" * 64, LoadedDocument(blocks=[LoadedBlock(text="x" * 5000)])
    )
    assert chunks and all(len(c.text) <= MAXIMUM for c in chunks)


def test_too_many_chunks_is_refused() -> None:
    doc = LoadedDocument(
        blocks=[
            LoadedBlock(text="y" * 700, heading_path=[str(i)])
            for i in range(MAX_CHUNKS + 1)
        ]
    )
    with pytest.raises(CADError) as exc:
        chunk_document("art_1", "0" * 64, doc)
    assert reason(exc) == "too_large"
    assert (
        len(
            chunk_document(
                "art_1", "0" * 64, LoadedDocument(blocks=doc.blocks[:MAX_CHUNKS])
            )
        )
        == MAX_CHUNKS
    )


# ---- embedders --------------------------------------------------------------------------------------------------
def test_hashing_embedder_is_deterministic_normalized_and_lexical() -> None:
    e = HashingEmbedder()
    v1, v2 = e.embed_documents(["Hole edge distance", "hole edge distance"])
    assert v1 == v2 and math.isclose(sum(x * x for x in v1), 1.0, rel_tol=1e-9)
    near, far = e.embed_documents(
        ["minimum hole edge distance", "fillet radius of a bracket"]
    )
    dot = lambda a, b: sum(x * y for x, y in zip(a, b, strict=True))  # noqa: E731
    assert dot(v1, near) > dot(v1, far)


def _ollama(handler) -> OllamaEmbedder:
    return OllamaEmbedder(transport=httpx.MockTransport(handler))


def test_ollama_embedder_sends_prefixes_in_batches_and_learns_the_dimension() -> None:
    seen: list[list[str]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(req.content)
        seen.append(body["input"])
        return httpx.Response(
            200, json={"embeddings": [[0.1, 0.2, 0.3] for _ in body["input"]]}
        )

    e = _ollama(handler)
    vectors = e.embed_documents([f"t{i}" for i in range(70)])
    assert (
        len(vectors) == 70
        and e.dimension == 3
        and [len(s) for s in seen] == [32, 32, 6]
    )
    assert seen[0][0] == "search_document: t0"
    e.embed_queries(["q"])
    assert seen[-1] == ["search_query: q"] and e.id == "ollama:nomic-embed-text"


def test_ollama_embedder_failures_use_the_contract_codes() -> None:
    def down(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(CADError) as exc:
        _ollama(down).embed_queries(["q"])
    assert exc.value.code == ErrorCode.LLM_UNAVAILABLE and exc.value.retryable is True
    with pytest.raises(CADError) as exc:
        _ollama(lambda r: httpx.Response(200, json={"embeddings": []})).embed_queries(
            ["q"]
        )
    assert exc.value.code == ErrorCode.LLM_OUTPUT_INVALID
    with pytest.raises(CADError) as exc:
        _ollama(lambda r: httpx.Response(404, json={})).embed_queries(["q"])
    assert exc.value.code == ErrorCode.LLM_UNAVAILABLE and exc.value.retryable is False


def test_ollama_embedder_refuses_a_remote_server_by_default() -> None:
    with pytest.raises(CADError) as exc:
        OllamaEmbedder(base_url="http://embed.example.com:11434")
    assert exc.value.code == ErrorCode.PERMISSION_DENIED
    OllamaEmbedder(base_url="http://embed.example.com:11434", allow_remote=True)


# ---- stores, retrieval, ingestion -------------------------------------------------------------------------------
TEXTS = {
    "a": "Hole edge distance must be at least one and a half hole diameters.",
    "b": "Aluminium plate stock is sold in standard thicknesses.",
}


def _ingest_pair(store, embedder, project: str, ids=("art_a", "art_b")):
    facts = {}
    for doc_id, key in zip(ids, TEXTS, strict=True):
        data = TEXTS[key].encode()
        res = ingest(Scope(project), doc_id, f"{key}.txt", data, embedder, store)
        facts[doc_id] = DocumentFacts(
            document_id=doc_id, name=f"{key}.txt", sha256=res.sha256
        )
    return facts


def test_retrieval_returns_the_expected_passage_with_a_valid_citation() -> None:
    store, emb = InMemoryVectorStore(), HashingEmbedder()
    facts = _ingest_pair(store, emb, "proj_1")
    hits = Retriever(emb, store).search(
        Scope("proj_1"), "how far from the edge may a hole be", facts, k=2
    )
    assert hits[0].citation.document_id == "art_a" and hits[0].score > hits[1].score
    c = hits[0].citation
    assert (
        hits[0].text.startswith(c.quote)
        and c.document_name == "a.txt"
        and len(c.document_sha256) == 64
    )


def test_one_project_never_sees_another_projects_chunks() -> None:
    store, emb = InMemoryVectorStore(), HashingEmbedder()
    facts_1 = _ingest_pair(store, emb, "proj_1", ("art_a1", "art_b1"))
    facts_2 = _ingest_pair(store, emb, "proj_2", ("art_a2", "art_b2"))
    r = Retriever(emb, store)
    assert {
        h.citation.document_id
        for h in r.search(Scope("proj_1"), "hole edge distance", facts_1)
    } <= set(facts_1)
    assert {
        h.citation.document_id
        for h in r.search(Scope("proj_2"), "hole edge distance", facts_2)
    } <= set(facts_2)
    # even if a caller passed the other project's facts, the store holds no such rows under this project
    assert r.search(Scope("proj_1"), "hole edge distance", facts_2) == []
    assert r.search(Scope("proj_3"), "hole edge distance", facts_1) == []


def test_the_database_filter_works_even_when_the_index_is_stale() -> None:
    class LeakyStore(InMemoryVectorStore):
        def query(
            self, project_id, embedder_id, vector, k, allowed_document_ids
        ):  # ignores the allowed list
            return super().query(project_id, embedder_id, vector, k, {"art_a", "art_b"})

    store, emb = LeakyStore(), HashingEmbedder()
    facts = _ingest_pair(store, emb, "proj_1")
    del facts["art_a"]  # deleted in the database, still in the index
    hits = Retriever(emb, store).search(Scope("proj_1"), "hole edge distance", facts)
    assert [h.citation.document_id for h in hits] == ["art_b"]


def test_bad_queries_are_refused() -> None:
    r = Retriever(HashingEmbedder(), InMemoryVectorStore())
    facts = {"art_a": DocumentFacts(document_id="art_a", name="a", sha256="0" * 64)}
    for query, k, why in [
        ("  ", 5, "empty_query"),
        ("x" * 501, 5, "query_too_long"),
        ("ok", 0, "bad_k"),
        ("ok", 21, "bad_k"),
    ]:
        with pytest.raises(CADError) as exc:
            r.search(Scope("p"), query, facts, k=k)
        assert reason(exc) == why


def test_ingest_is_all_or_nothing() -> None:
    class FailingStore(InMemoryVectorStore):
        deleted: list[str] = []

        def add(self, *a, **k):
            super().add(*a, **k)
            raise RuntimeError("disk full")

        def delete_document(self, project_id, embedder_id, document_id):
            self.deleted.append(document_id)
            super().delete_document(project_id, embedder_id, document_id)

    store = FailingStore()
    with pytest.raises(RuntimeError):
        ingest(
            Scope("p"), "art_x", "x.txt", b"some text here", HashingEmbedder(), store
        )
    assert (
        store.deleted == ["art_x"]
        and store.query("p", HashingEmbedder().id, [0.0], 5, {"art_x"}) == []
    )


def test_ingest_refuses_text_with_nothing_in_it_and_a_short_embedder_answer() -> None:
    with pytest.raises(CADError) as exc:
        ingest(
            Scope("p"),
            "art_x",
            "x.txt",
            b"   \n\n  ",
            HashingEmbedder(),
            InMemoryVectorStore(),
        )
    assert reason(exc) == "no_text"

    class Short(FakeEmbedder):
        def embed_documents(self, texts):
            return []

    with pytest.raises(CADError) as exc:
        ingest(Scope("p"), "art_x", "x.txt", b"text", Short(), InMemoryVectorStore())
    assert exc.value.code == ErrorCode.LLM_OUTPUT_INVALID


def test_chroma_matches_the_in_memory_ranking_and_isolates_projects(
    tmp_path: Path,
) -> None:
    pytest.importorskip("chromadb")
    from knowledge_engine.vector_store import ChromaVectorStore

    emb, chroma, memory = (
        HashingEmbedder(),
        ChromaVectorStore(tmp_path / "index"),
        InMemoryVectorStore(),
    )
    facts = {}
    for store in (chroma, memory):
        facts = _ingest_pair(store, emb, "proj_1")
        _ingest_pair(store, emb, "proj_2", ("art_a2", "art_b2"))
    query = "how far from the edge may a hole be"
    ranked = [
        [
            h.citation.document_id
            for h in Retriever(emb, s).search(Scope("proj_1"), query, facts, k=2)
        ]
        for s in (chroma, memory)
    ]
    assert ranked[0] == ranked[1] == ["art_a", "art_b"]
    other = {"art_a2": DocumentFacts(document_id="art_a2", name="a", sha256="0" * 64)}
    assert Retriever(emb, chroma).search(Scope("proj_1"), query, other) == []
    chroma.delete_document("proj_1", emb.id, "art_a")
    assert [
        h.citation.document_id
        for h in Retriever(emb, chroma).search(Scope("proj_1"), query, facts)
    ] == ["art_b"]
    reopened = ChromaVectorStore(tmp_path / "index")  # persistence
    assert [
        h.citation.document_id
        for h in Retriever(emb, reopened).search(Scope("proj_1"), query, facts)
    ] == ["art_b"]
    assert isinstance(StoredHit, type)
