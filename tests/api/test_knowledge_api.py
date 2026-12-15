"""F26 step 5: knowledge and rule-pack routes over HTTP (envelope, roles, isolation, idempotency, limits)."""

from __future__ import annotations

import pytest
import yaml
from api_support import V1, Api

from knowledge_engine.embeddings import HashingEmbedder
from knowledge_engine.vector_store import InMemoryVectorStore

EDGE = b"# Plates\n\n## Holes\n\nA hole center must sit at least one and a half diameters from the plate edge.\n"
OCTET = {"Content-Type": "application/octet-stream"}


@pytest.fixture
def kapi(api: Api) -> Api:
    api.runtime.knowledge_store = InMemoryVectorStore()
    api.runtime.knowledge_embedder = HashingEmbedder()
    return api


def up(client, project: str, data: bytes = EDGE, name: str = "edge.md", **headers: str):  # noqa: ANN001, ANN201
    return client.post(
        f"{V1}/projects/{project}/knowledge",
        params={"filename": name},
        content=data,
        headers={**OCTET, **headers},
    )


def pack(version: int = 1, maximum: int = 6) -> bytes:
    return yaml.safe_dump(
        {
            "pack": {"id": "shop", "version": version, "title": "Test values"},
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


def test_upload_list_get_chunks_search_delete_over_http(kapi: Api) -> None:
    api, project = kapi, kapi.project()
    r = up(api.client, project)
    assert r.status_code == 201, r.text
    doc = r.json()
    base = f"{V1}/projects/{project}/knowledge"
    assert api.client.get(base).json()["items"][0]["id"] == doc["id"]
    assert (
        api.client.get(f"{base}/{doc['id']}").json()["chunk_count"]
        == doc["chunk_count"]
    )
    chunks = api.client.get(f"{base}/{doc['id']}/chunks?limit=1").json()
    assert chunks["items"][0]["heading_path"] == ["Plates", "Holes"]
    found = api.client.post(
        f"{base}/search", json={"query": "how far from the edge may a hole be", "k": 3}
    )
    assert found.status_code == 200
    hit = found.json()["hits"][0]
    assert (
        hit["citation"]["document_id"] == doc["id"]
        and hit["citation"]["quote"] in hit["text"]
    )
    assert "not verified requirements" in found.json()["note"]
    assert str(api.runtime.workspace) not in r.text + found.text
    assert api.client.delete(f"{base}/{doc['id']}").json() == {
        "id": doc["id"],
        "deleted": True,
    }
    assert api.client.get(f"{base}/{doc['id']}").status_code == 404
    assert (
        api.client.post(f"{base}/search", json={"query": "hole edge"}).json()["hits"]
        == []
    )


def test_errors_use_the_envelope_with_reasons(kapi: Api) -> None:
    api, project = kapi, kapi.project()
    bad = up(api.client, project, b"", "e.txt")
    assert (
        bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_PARAMETERS"
    )
    assert "empty" in bad.json()["error"]["message"].lower()
    assert up(api.client, project, b"hi", "x.exe").status_code == 422
    up(api.client, project)
    dup = up(api.client, project, name="again.md")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "CONFLICT"
    assert set(dup.json()) == {"error"} and set(dup.json()["error"]) == {
        "code",
        "message",
        "correlation_id",
        "retryable",
    }


def test_an_oversized_body_is_refused_while_streaming(kapi: Api) -> None:
    api, project = kapi, kapi.project()
    r = up(api.client, project, b"x" * (20 * 1024 * 1024 + 1), "big.txt")
    assert (
        r.status_code == 422
        and r.json()["error"]["code"] == "INVALID_PARAMETERS"
        and "file" in r.json()["error"]["message"]
    )
    r = api.client.post(
        f"{V1}/projects/{project}/rule-packs",
        content=b"#" * (64 * 1024 + 1),
        headers=OCTET,
    )
    assert r.status_code == 422 and "rule pack" in r.json()["error"]["message"]


def test_idempotency_replays_the_same_upload_and_refuses_key_reuse(kapi: Api) -> None:
    api, project = kapi, kapi.project()
    first = up(api.client, project, **{"Idempotency-Key": "k-1"})
    again = up(api.client, project, **{"Idempotency-Key": "k-1"})
    assert (
        first.status_code == 201
        and again.status_code == 200
        and again.headers["Idempotent-Replay"] == "true"
    )
    assert (
        again.json() == first.json()
        and len(api.client.get(f"{V1}/projects/{project}/knowledge").json()["items"])
        == 1
    )
    clash = up(
        api.client, project, b"a different file", "o.txt", **{"Idempotency-Key": "k-1"}
    )
    assert clash.status_code == 409
    assert (
        up(api.client, project, EDGE, **{"Idempotency-Key": "bad key!"}).status_code
        == 422
    )
    rule = api.client.post(
        f"{V1}/projects/{project}/rule-packs",
        content=pack(),
        headers={**OCTET, "Idempotency-Key": "r-1"},
    )
    rule2 = api.client.post(
        f"{V1}/projects/{project}/rule-packs",
        content=pack(),
        headers={**OCTET, "Idempotency-Key": "r-1"},
    )
    assert (
        rule.status_code == 201
        and rule2.status_code == 200
        and rule2.json() == rule.json()
    )


def test_roles_over_http(kapi: Api) -> None:
    api, project = kapi, kapi.project()
    up(api.client, project)
    viewer = api.add_member(project, "viewer@example.test", "viewer")
    base = f"{V1}/projects/{project}"
    assert viewer.get(f"{base}/knowledge").status_code == 200
    assert viewer.post(f"{base}/knowledge/search", json={"query": "hole edge"}).json()[
        "hits"
    ]
    assert viewer.get(f"{base}/rule-packs").status_code == 200
    assert up(viewer, project, b"other text", "o.txt").status_code == 403
    assert (
        viewer.post(f"{base}/rule-packs", content=pack(), headers=OCTET).status_code
        == 403
    )
    doc = api.client.get(f"{base}/knowledge").json()["items"][0]["id"]
    assert viewer.delete(f"{base}/knowledge/{doc}").status_code == 403
    engineer = api.add_member(project, "eng@example.test", "engineer")
    assert (
        up(engineer, project, b"engineer notes on plates", "e.txt").status_code == 201
    )


def test_another_organization_sees_nothing(kapi: Api) -> None:
    api, project = kapi, kapi.project()
    doc = up(api.client, project).json()["id"]
    bob = api.sign_in("bob@example.test")
    mine = bob.post(f"{V1}/projects", json={"name": "bobs"}).json()["id"]
    up(bob, mine, EDGE + b"\nBob only.\n")
    base = f"{V1}/projects/{project}"
    for method, path, body in (
        ("GET", "/knowledge", None),
        ("GET", f"/knowledge/{doc}", None),
        ("GET", f"/knowledge/{doc}/chunks", None),
        ("DELETE", f"/knowledge/{doc}", None),
        ("POST", "/knowledge/search", {"query": "hole"}),
        ("GET", "/rule-packs", None),
    ):
        r = bob.request(method, base + path, json=body)
        assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND", (
            method,
            path,
        )
    # his own project cannot reach alice's document by id, and search never crosses over
    assert bob.get(f"{V1}/projects/{mine}/knowledge/{doc}").status_code == 404
    hits = bob.post(
        f"{V1}/projects/{mine}/knowledge/search", json={"query": "hole edge diameters"}
    ).json()["hits"]
    assert hits and all(h["citation"]["document_id"] != doc for h in hits)
    assert api.client.get(f"{base}/knowledge/{doc}").status_code == 200


def test_rule_pack_routes(kapi: Api) -> None:
    api, project = kapi, kapi.project()
    base = f"{V1}/projects/{project}/rule-packs"
    v1 = api.client.post(base, content=pack(1), headers=OCTET)
    assert (
        v1.status_code == 201
        and v1.json()["rules"][0]["check"] == "hole_count_max"
        and "not compliance" in v1.json()["note"]
    )
    assert api.client.post(base, content=pack(1, 9), headers=OCTET).status_code == 409
    v2 = api.client.post(base, content=pack(2, 8), headers=OCTET).json()
    assert {i["id"]: i["active"] for i in api.client.get(base).json()["items"]} == {
        v2["id"]: True,
        v1.json()["id"]: False,
    }
    assert [
        i["id"]
        for i in api.client.get(base, params={"active_only": "true"}).json()["items"]
    ] == [v2["id"]]
    bad = api.client.post(
        base, content=b"pack: !!python/object/apply:os.system ['id']", headers=OCTET
    )
    assert (
        bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_PARAMETERS"
    )
    assert api.client.post(f"{base}/{v2['id']}/deactivate").json()["active"] is False
    assert api.client.get(base, params={"active_only": "true"}).json()["items"] == []
