"""F27 workflows over HTTP: create, versions, import and export, dry run, macro, roles, isolation."""

from __future__ import annotations

import json

import pytest
from api_support import V1, Api
from workflows_support import NEW, body_from_request, definition, finished_flagship

from automation_engine.workflows import export_workflow
from tests.unit.workflow_support import plate_workflow


def base(project: str) -> str:
    return f"{V1}/projects/{project}/workflows"


def make(api: Api, project: str, **headers: str):  # noqa: ANN201
    return api.client.post(
        base(project), json={"definition": definition()}, headers=headers
    )


def test_create_list_get_and_the_envelope(api: Api) -> None:
    project = api.project()
    r = make(api, project)
    assert r.status_code == 201, r.text
    wf = r.json()
    assert (
        wf["id"].startswith("wf_")
        and wf["version"] == 1
        and wf["step_count"] == 3
        and wf["origin"] == "created"
    )
    assert api.client.get(base(project)).json()["items"][0]["id"] == wf["id"]
    got = api.client.get(f"{base(project)}/{wf['id']}").json()
    assert got["definition"]["name"] == "Mounting plate" and got["versions"] == [1]
    assert str(api.runtime.workspace) not in r.text
    missing = api.client.get(f"{base(project)}/wf_{'0' * 32}")
    assert missing.status_code == 404 and set(missing.json()["error"]) == {
        "code",
        "message",
        "correlation_id",
        "retryable",
    }


def test_a_workflow_made_from_a_finished_request_must_reproduce_it(api: Api) -> None:
    project = api.project()
    rid = finished_flagship(api, project)
    ok = api.client.post(base(project), json=body_from_request(api, project, rid))
    assert ok.status_code == 201, ok.text
    assert (
        ok.json()["origin"] == "from_request" and ok.json()["source_request_id"] == rid
    )
    wrong = body_from_request(api, project, rid)
    wrong["original_values"] = {**wrong["original_values"], "edge_offset": 11}
    bad = api.client.post(base(project), json=wrong)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "PLAN_INVALID"
    assert (
        len(api.client.get(base(project)).json()["items"]) == 1
    )  # the failed one was not saved


def test_a_request_that_has_not_finished_cannot_be_a_source(api: Api) -> None:
    project = api.project()
    state = api.to_approval(project)  # waiting for approval, not finished
    r = api.client.post(
        base(project), json={"from_request_id": state["id"], "name": "x"}
    )
    assert r.status_code in (404, 409), r.text


def test_give_either_a_definition_or_a_request_not_both_or_neither(api: Api) -> None:
    project = api.project()
    assert api.client.post(base(project), json={}).status_code == 422
    assert (
        api.client.post(
            base(project),
            json={"definition": definition(), "from_request_id": "req_" + "0" * 32},
        ).status_code
        == 422
    )


def test_edits_make_new_versions_and_need_the_hash_you_read(api: Api) -> None:
    project = api.project()
    wf = make(api, project).json()
    edited = definition()
    edited["description"] = "Changed."
    url = f"{base(project)}/{wf['id']}"
    assert (
        api.client.put(url, json={"definition": edited}).status_code == 409
    )  # no If-Match
    assert (
        api.client.put(
            url, json={"definition": edited}, headers={"If-Match": "0" * 64}
        ).status_code
        == 409
    )
    v2 = api.client.put(
        url, json={"definition": edited}, headers={"If-Match": wf["content_hash"]}
    )
    assert (
        v2.status_code == 200
        and v2.json()["version"] == 2
        and v2.json()["content_hash"] != wf["content_hash"]
    )
    again = api.client.put(
        url,
        json={"definition": edited},
        headers={"If-Match": v2.json()["content_hash"]},
    )
    assert again.json()["version"] == 2  # unchanged content: no new version
    assert api.client.get(url).json()["versions"] == [1, 2]
    assert (
        api.client.get(f"{url}?version=1").json()["description"]
        == "Rectangular plate, four corner holes."
    )
    bad = definition()
    bad["steps"][0]["operation"] = "run_macro"
    r = api.client.put(
        url, json={"definition": bad}, headers={"If-Match": v2.json()["content_hash"]}
    )
    assert (
        r.json()["error"]["code"] == "UNKNOWN_OPERATION"
    )  # HTTP 404 by the frozen C2 table; the code says what is wrong
    assert api.client.get(url).json()["version"] == 2


def test_delete_hides_every_version(api: Api) -> None:
    project = api.project()
    wf = make(api, project).json()
    assert api.client.delete(f"{base(project)}/{wf['id']}").status_code == 204
    assert api.client.get(f"{base(project)}/{wf['id']}").status_code == 404
    assert api.client.get(base(project)).json()["items"] == []


def test_export_then_import_over_http(api: Api) -> None:
    project = api.project()
    wf = make(api, project).json()
    exported = api.client.post(f"{base(project)}/{wf['id']}/export")
    assert (
        exported.status_code == 200
        and "attachment" in exported.headers["content-disposition"]
    )
    assert "proj_" not in exported.text and "usr_" not in exported.text
    imported = api.client.post(f"{base(project)}/import", content=exported.content)
    assert (
        imported.status_code == 201
        and imported.json()["origin"] == "imported"
        and imported.json()["id"] != wf["id"]
    )
    assert (
        imported.json()["content_hash"]
        == exported.headers["x-content-sha256"]
        == json.loads(exported.text)["content_hash"]
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["workflow"]["steps"][0].update(operation="run_macro"),
        lambda d: d["workflow"].update(script="x"),
        lambda d: d["workflow"].update(name="changed after the hash was made"),
    ],
)
def test_a_bad_import_is_refused_and_stores_nothing(api: Api, mutate) -> None:  # noqa: ANN001
    project = api.project()
    doc = json.loads(export_workflow(plate_workflow()))
    mutate(doc)
    r = api.client.post(f"{base(project)}/import", content=json.dumps(doc).encode())
    assert r.status_code in (404, 422) and r.json()["error"]["code"] in (
        "UNKNOWN_OPERATION",
        "INVALID_PARAMETERS",
    )
    assert api.client.get(base(project)).json()["items"] == []


def test_an_oversize_import_is_refused_while_streaming(api: Api) -> None:
    project = api.project()
    r = api.client.post(f"{base(project)}/import", content=b" " * (256 * 1024 + 1))
    assert (
        r.status_code == 422
        and "too_large" in json.dumps(r.json())
        or "larger" in r.json()["error"]["message"]
    )


def test_dry_run_builds_the_plan_without_writing_anything(api: Api) -> None:
    project = api.project()
    wf = make(api, project).json()
    r = api.client.post(
        f"{base(project)}/{wf['id']}/dry-run",
        json={"values": NEW, "document_name": "plate150"},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert (
        out["can_run"] is True
        and out["policy"]["approval_required"] is True
        and out["plan"]["document_name"] == "plate150"
    )
    assert out["plan"]["steps"][1]["params"]["length"]["value"] == 12
    assert len(out["plan_hash"]) == 64
    assert api.adapter.recorded == [] if hasattr(api.adapter, "recorded") else True
    assert api.client.get(f"{V1}/projects/{project}/documents").json()["items"] == []


def test_dry_run_asks_for_missing_values_and_refuses_bad_ones(api: Api) -> None:
    project = api.project()
    wf = make(api, project).json()
    url = f"{base(project)}/{wf['id']}/dry-run"
    missing = api.client.post(url, json={"values": {"plate_length": 150}})
    assert (
        missing.status_code == 422
        and missing.json()["error"]["code"] == "MISSING_REQUIRED_PARAMETER"
    )
    assert (
        api.client.post(url, json={"values": {**NEW, "plate_length": 5}}).status_code
        == 422
    )
    assert api.client.post(url, json={"values": {**NEW, "ghost": 1}}).status_code == 422
    assert (
        api.client.post(url, json={"values": NEW, "document_name": "../x"}).status_code
        == 422
    )


def test_the_macro_is_a_deterministic_download(api: Api) -> None:
    project = api.project()
    wf = make(api, project).json()
    url = f"{base(project)}/{wf['id']}/macro"
    a = api.client.post(url, json={"values": NEW, "document_name": "plate150"})
    b = api.client.post(url, json={"values": NEW, "document_name": "plate150"})
    assert (
        a.status_code == 200
        and a.text == b.text
        and "attachment" in a.headers["content-disposition"]
    )
    import hashlib

    assert a.headers["x-content-sha256"] == hashlib.sha256(a.content).hexdigest()
    compile(a.text, "macro", "exec")


def test_roles_and_isolation(api: Api) -> None:
    project = api.project()
    wf = make(api, project).json()
    viewer = api.add_member(project, "view@example.test", "viewer")
    engineer = api.add_member(project, "eng@example.test", "engineer")
    outsider = api.sign_in("out@example.test")
    url = f"{base(project)}/{wf['id']}"
    assert (
        viewer.get(url).status_code == 200
        and viewer.get(base(project)).status_code == 200
    )
    assert (
        viewer.post(base(project), json={"definition": definition()}).status_code == 403
    )
    assert viewer.post(f"{url}/dry-run", json={"values": NEW}).status_code == 403
    assert viewer.delete(url).status_code == 403
    assert (
        engineer.post(base(project), json={"definition": definition()}).status_code
        == 201
    )
    assert (
        outsider.get(url).status_code == 404
        and outsider.get(base(project)).status_code == 404
    )
    assert api.anonymous().get(url).status_code == 401


def test_idempotency_key_returns_the_same_workflow(api: Api) -> None:
    project = api.project()
    first = make(api, project, **{"Idempotency-Key": "wf-1"})
    again = make(api, project, **{"Idempotency-Key": "wf-1"})
    assert (
        first.status_code == 201
        and again.status_code == 200
        and again.headers["Idempotent-Replay"] == "true"
    )
    assert (
        again.json() == first.json()
        and len(api.client.get(base(project)).json()["items"]) == 1
    )
