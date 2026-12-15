"""F26 step 4: KnowledgeService on a real database and workspace (no HTTP yet; routes come in step 5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from api_support import V1, Api
from sqlalchemy import select

from backend.app.database.models import AuditLog
from backend.app.services.knowledge import (
    MAX_DOCUMENTS,
    KnowledgeService,
    load_active_packs,
)
from backend.app.repositories.base import Scope
from common.errors import CADError, ErrorCode
from knowledge_engine.embeddings import FakeEmbedder, HashingEmbedder
from knowledge_engine.vector_store import InMemoryVectorStore

EDGE = b"# Plates\n\n## Holes\n\nA hole center must sit at least one and a half diameters from the plate edge.\n"
STOCK = b"Aluminium plate stock is sold in standard thicknesses and the sheet sizes vary by supplier."
SECRET = "zzq-secret-marker-7731"


@pytest.fixture
def knowledge_api(api: Api):  # noqa: ANN201
    api.runtime.knowledge_store = InMemoryVectorStore()
    api.runtime.knowledge_embedder = HashingEmbedder()
    return api


def svc(api: Api, actor: str | None = None) -> KnowledgeService:
    return KnowledgeService(api.runtime, actor or api.user_id)


def user_id(client) -> str:  # noqa: ANN001
    return client.get(f"{V1}/auth/me").json()["id"]


def audit_rows(api: Api, project: str) -> list[AuditLog]:
    with api.runtime.session_factory() as s:
        return list(s.scalars(select(AuditLog).where(AuditLog.project_id == project)))


def files(api: Api, project: str, kind: str = "knowledge") -> list[str]:
    folder = api.runtime.workspace / kind / project
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def refused(fn, code: ErrorCode, reason: str | None = None) -> CADError:  # noqa: ANN001
    with pytest.raises(CADError) as exc:
        fn()
    assert exc.value.code == code
    if reason:
        assert exc.value.details["reason"] == reason
    return exc.value


def test_add_list_get_chunks_and_search_with_a_citation(knowledge_api: Api) -> None:
    api, project = knowledge_api, knowledge_api.project()
    s = svc(api)
    doc = s.add(project, "../shop/edge rules.md", EDGE)
    assert (
        doc["name"] == "edge rules.md"
        and doc["kind"] == "markdown"
        and doc["chunk_count"] >= 1
        and doc["id"].startswith("art_")
    )
    s.add(project, "stock.txt", STOCK)
    page = s.list(project, 10, None)
    assert [d["name"] for d in page.items] == ["edge rules.md", "stock.txt"] or len(
        page.items
    ) == 2
    assert s.get(project, doc["id"])["sha256"] == doc["sha256"]
    chunks = s.chunks(project, doc["id"], 1, None)
    assert (
        chunks["items"][0]["heading_path"] == ["Plates", "Holes"]
        and "diameters" in chunks["items"][0]["text"]
    )
    found = s.search(project, "how far from the edge should a hole be", k=2)
    top = found["hits"][0]
    assert top["citation"]["document_id"] == doc["id"] and top["citation"][
        "heading_path"
    ] == ["Plates", "Holes"]
    assert (
        top["citation"]["quote"] in top["text"]
        and "not verified requirements" in found["note"]
    )
    assert str(api.runtime.workspace) not in json.dumps([doc, chunks, found])


def test_the_audit_log_holds_counts_and_ids_but_no_text(knowledge_api: Api) -> None:
    api, project = knowledge_api, knowledge_api.project()
    svc(api).add(project, "n.txt", f"{SECRET} is in this document".encode())
    svc(api).search(project, f"find {SECRET}")
    kinds = {r.kind for r in audit_rows(api, project)}
    assert {"knowledge.added", "knowledge.searched"} <= kinds
    assert SECRET not in json.dumps([r.data for r in audit_rows(api, project)])


def test_duplicates_and_bad_files_are_refused_and_leave_nothing(
    knowledge_api: Api,
) -> None:
    api, project = knowledge_api, knowledge_api.project()
    s = svc(api)
    s.add(project, "a.txt", STOCK)
    err = refused(
        lambda: s.add(project, "copy.txt", STOCK), ErrorCode.CONFLICT, "duplicate"
    )
    assert err.details["document_id"].startswith("art_")
    before = files(api, project)
    for data, name, why in [
        (b"", "e.txt", "empty"),
        (b"bin\x00ary", "b.txt", "parse_failed"),
        (b"hi", "x.exe", "unsupported_type"),
        (b"text", "fake.pdf", "type_mismatch"),
    ]:
        refused(
            lambda d=data, n=name: s.add(project, n, d),
            ErrorCode.INVALID_PARAMETERS,
            why,
        )
    assert files(api, project) == before and len(s.list(project, 50, None).items) == 1


def test_a_failing_embedder_leaves_no_row_file_or_index_entry(
    knowledge_api: Api,
) -> None:
    api, project = knowledge_api, knowledge_api.project()

    class Down(FakeEmbedder):
        def embed_documents(self, texts):  # noqa: ANN001, ANN201
            raise CADError(ErrorCode.LLM_UNAVAILABLE, "down", retryable=True)

    api.runtime.knowledge_embedder = Down()
    refused(lambda: svc(api).add(project, "a.txt", STOCK), ErrorCode.LLM_UNAVAILABLE)
    assert files(api, project) == [] and svc(api).list(project, 50, None).items == []


def test_roles_and_membership(knowledge_api: Api) -> None:
    api, project = knowledge_api, knowledge_api.project()
    svc(api).add(project, "a.txt", STOCK)
    viewer = user_id(api.add_member(project, "viewer@example.test", "viewer"))
    reviewer = user_id(api.add_member(project, "rev@example.test", "reviewer"))
    for who in (viewer, reviewer):
        assert svc(api, who).search(project, "aluminium stock")["hits"]
        refused(
            lambda w=who: svc(api, w).add(project, "b.txt", b"another text"),
            ErrorCode.PERMISSION_DENIED,
        )
        refused(
            lambda w=who: svc(api, w).add_rule_pack(project, b"x"),
            ErrorCode.PERMISSION_DENIED,
        )
    outsider = user_id(api.sign_in("eve@example.test"))
    refused(
        lambda: svc(api, outsider).search(project, "aluminium"), ErrorCode.NOT_FOUND
    )
    refused(lambda: svc(api, outsider).list(project, 10, None), ErrorCode.NOT_FOUND)
    engineer = user_id(api.add_member(project, "eng@example.test", "engineer"))
    assert svc(api, engineer).add(project, "c.txt", b"engineer notes on plates")["id"]


def test_one_project_never_sees_anothers_documents_even_for_the_same_user(
    knowledge_api: Api,
) -> None:
    api = knowledge_api
    a, b = api.project("A"), api.project("B")
    other = api.sign_in("bob@example.test")
    c = other.post(f"{V1}/projects", json={"name": "C"}).json()["id"]
    s = svc(api)
    doc_a = s.add(a, "edge.md", EDGE)
    doc_b = s.add(b, "edge.md", EDGE + b"\nProject B only.\n")
    doc_c = svc(api, user_id(other)).add(c, "edge.md", EDGE + b"\nProject C only.\n")
    for project, own, foreign in (
        (a, doc_a, (doc_b, doc_c)),
        (b, doc_b, (doc_a, doc_c)),
    ):
        ids = {
            h["citation"]["document_id"]
            for h in s.search(project, "hole edge diameters plate")["hits"]
        }
        assert ids == {own["id"]}
        for f in foreign:
            refused(lambda p=project, f=f: s.get(p, f["id"]), ErrorCode.NOT_FOUND)
            refused(
                lambda p=project, f=f: s.chunks(p, f["id"], 5, None),
                ErrorCode.NOT_FOUND,
            )
            refused(lambda p=project, f=f: s.delete(p, f["id"]), ErrorCode.NOT_FOUND)
    refused(lambda: s.get(c, doc_a["id"]), ErrorCode.NOT_FOUND)  # alice is outside C
    assert (
        svc(api, user_id(other)).search(c, "hole edge")["hits"][0]["citation"][
            "document_id"
        ]
        == doc_c["id"]
    )
    assert files(api, a) == sorted([f"{doc_a['id']}.md", f"{doc_a['id']}.chunks.json"])


def test_delete_hides_the_document_even_if_the_index_still_holds_it(
    knowledge_api: Api,
) -> None:
    api, project = knowledge_api, knowledge_api.project()
    s = svc(api)
    doc = s.add(project, "edge.md", EDGE)
    embedder, store = api.runtime.knowledge_backend()
    chunks = json.loads(
        Path(
            api.runtime.workspace / "knowledge" / project / f"{doc['id']}.chunks.json"
        ).read_text()
    )
    from knowledge_engine.models import KnowledgeChunk

    kept = [KnowledgeChunk.model_validate(c) for c in chunks]
    assert s.delete(project, doc["id"]) == {"id": doc["id"], "deleted": True}
    assert files(api, project) == [] and s.list(project, 10, None).items == []
    refused(lambda: s.get(project, doc["id"]), ErrorCode.NOT_FOUND)
    store.add(
        project, embedder.id, kept, embedder.embed_documents([c.text for c in kept])
    )  # a stale index entry
    assert s.search(project, "hole edge diameters")["hits"] == []
    assert "knowledge.removed" in {r.kind for r in audit_rows(api, project)}


def test_a_missing_or_stale_index_is_rebuilt_from_the_stored_chunks(
    knowledge_api: Api,
) -> None:
    api, project = knowledge_api, knowledge_api.project()
    s = svc(api)
    doc = s.add(project, "edge.md", EDGE)
    api.runtime.knowledge_store = (
        InMemoryVectorStore()
    )  # as after a restart without Chroma
    api.runtime._knowledge_ready.clear()
    assert (
        s.search(project, "hole edge diameters")["hits"][0]["citation"]["document_id"]
        == doc["id"]
    )
    api.runtime.knowledge_embedder = HashingEmbedder(
        256
    )  # another embedder: reindexed, row updated
    api.runtime.knowledge_store = InMemoryVectorStore()
    assert (
        s.search(project, "hole edge diameters")["hits"]
        and s.get(project, doc["id"])["embedder_id"] == "hashing-256-v2"
    )
    (
        api.runtime.workspace / "knowledge" / project / f"{doc['id']}.chunks.json"
    ).unlink()
    api.runtime.knowledge_store = InMemoryVectorStore()
    api.runtime._knowledge_ready.clear()
    assert s.search(project, "hole")["not_searched"] == [doc["id"]]


def test_the_document_limit(
    knowledge_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api, project = knowledge_api, knowledge_api.project()
    monkeypatch.setattr("backend.app.services.knowledge.MAX_DOCUMENTS", 2)
    s = svc(api)
    s.add(project, "1.txt", b"first text")
    s.add(project, "2.txt", b"second text")
    refused(
        lambda: s.add(project, "3.txt", b"third text"),
        ErrorCode.CONFLICT,
        "limit_reached",
    )
    assert MAX_DOCUMENTS == 200


# ---- rule packs -----------------------------------------------------------------------------------------------------
def pack_yaml(version: int = 1, pack_id: str = "shop", maximum: int = 6) -> bytes:
    return yaml.safe_dump(
        {
            "pack": {"id": pack_id, "version": version, "title": "Test values"},
            "rules": [
                {
                    "id": "count",
                    "title": "Hole count",
                    "check": "hole_count_max",
                    "params": {"max": maximum},
                }
            ],
        }
    ).encode()


def test_rule_pack_versions_activation_and_audit(knowledge_api: Api) -> None:
    api, project = knowledge_api, knowledge_api.project()
    s = svc(api)
    v1 = s.add_rule_pack(project, pack_yaml(1))
    assert (
        v1["active"]
        and v1["integrity_ok"]
        and v1["rules"][0]["params"] == {"max": 6}
        and "not compliance" in v1["note"]
    )
    refused(
        lambda: s.add_rule_pack(project, pack_yaml(1, maximum=9)),
        ErrorCode.CONFLICT,
        "version_not_newer",
    )
    v2 = s.add_rule_pack(project, pack_yaml(2, maximum=8))
    listing = {p["id"]: p["active"] for p in s.list_rule_packs(project)}
    assert listing == {v1["id"]: False, v2["id"]: True}
    assert [p["id"] for p in s.list_rule_packs(project, active_only=True)] == [v2["id"]]
    assert s.add_rule_pack(project, pack_yaml(1, pack_id="other"))[
        "active"
    ]  # another pack id is independent
    assert [
        p.pack.version
        for p in load_active_packs(api.runtime, Scope(api.user_id, project))
        if p.pack.id == "shop"
    ] == [2]
    assert s.deactivate_rule_pack(project, v2["id"])["active"] is False
    assert {"rules.added", "rules.deactivated"} <= {
        r.kind for r in audit_rows(api, project)
    }


def test_a_bad_rule_pack_stores_nothing_and_a_tampered_one_is_never_loaded(
    knowledge_api: Api,
) -> None:
    api, project = knowledge_api, knowledge_api.project()
    s = svc(api)
    refused(
        lambda: s.add_rule_pack(
            project, b"pack: !!python/object/apply:os.system ['id']"
        ),
        ErrorCode.INVALID_PARAMETERS,
        "bad_yaml",
    )
    assert files(api, project, "rule_packs") == [] and s.list_rule_packs(project) == []
    row = s.add_rule_pack(project, pack_yaml())
    path = api.runtime.workspace / "rule_packs" / project / f"{row['id']}.yaml"
    path.write_bytes(pack_yaml(maximum=9999))  # changed on disk
    assert s.list_rule_packs(project)[0]["integrity_ok"] is False
    refused(
        lambda: load_active_packs(api.runtime, Scope(api.user_id, project)),
        ErrorCode.INTERNAL_ERROR,
        "integrity",
    )


def test_rule_packs_are_per_project(knowledge_api: Api) -> None:
    api = knowledge_api
    a, b = api.project("A"), api.project("B")
    svc(api).add_rule_pack(a, pack_yaml())
    assert (
        svc(api).list_rule_packs(b) == []
        and load_active_packs(api.runtime, Scope(api.user_id, b)) == []
    )
    refused(
        lambda: svc(api).deactivate_rule_pack(b, svc(api).list_rule_packs(a)[0]["id"]),
        ErrorCode.NOT_FOUND,
    )


def test_default_backend_builds_from_the_environment(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CADSTUDIO_KNOWLEDGE_EMBEDDER", "hashing")
    embedder, store = api.runtime.knowledge_backend()
    assert embedder.id.startswith("hashing") and store is not None
    api.runtime.knowledge_embedder = None
    monkeypatch.setenv("CADSTUDIO_KNOWLEDGE_EMBEDDER", "nonsense")
    refused(api.runtime.knowledge_backend, ErrorCode.INVALID_PARAMETERS)
