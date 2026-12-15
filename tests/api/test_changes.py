"""F21: change requests, impact reports and staged revisions through the API (MockAdapter, no FreeCAD)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from api_support import V1, Api, fcstd_bytes
from changes_support import ChangeMock

from common.errors import CADError, ErrorCode


@pytest.fixture
def world(tmp_path: Path):  # noqa: ANN201
    adapter = ChangeMock(tmp_path / "exports")
    api = Api(tmp_path, adapter=adapter)
    project = api.project()
    base = fcstd_bytes()
    assert (
        api.client.post(
            f"{V1}/projects/{project}/documents/plate/import",
            content=base,
            headers={"Content-Type": "application/octet-stream"},
        ).status_code
        == 201
    )
    yield api, project, adapter, base
    api.runtime.close()


def change(
    api: Api,
    project: str,
    value: float = 10.0,
    *,
    feature: str = "holes",
    parameter: str = "diameter",
    client=None,
    **headers: str,
):  # noqa: ANN001, ANN201
    return (client or api.client).post(
        f"{V1}/projects/{project}/changes",
        headers=headers,
        json={
            "document": "plate",
            "feature_id": feature,
            "parameter": parameter,
            "new_value": {"value": value, "unit": "mm"},
        },
    )


def revisions(api: Api, project: str) -> list[dict]:
    return api.client.get(f"{V1}/projects/{project}/documents/plate/revisions").json()[
        "items"
    ]


def approve(api: Api, project: str, view: dict, client=None, **body):  # noqa: ANN001, ANN201
    return (client or api.client).post(
        f"{V1}/projects/{project}/changes/{view['id']}/approve",
        json=body or {"report_hash": view["report_hash"]},
    )


def test_hole_8_to_10_report_lists_hole_and_new_volume_and_changes_nothing(world):
    api, project, _, base = world
    response = change(api, project)
    assert response.status_code == 201, response.text
    view = response.json()
    assert (
        view["status"] == "analyzed"
        and view["approvable"]
        and view["document"] == "plate"
    )
    report = view["report"]
    assert report["change"] == {
        "feature_id": "holes",
        "parameter": "diameter",
        "old_mm": 8.0,
        "new_mm": 10.0,
    }
    assert [(f["id"], f["relation"]) for f in report["affected_features"]] == [
        ("holes_sketch", "edited"),
        ("holes", "downstream"),
    ]
    assert (
        report["geometry"]["volume_mm3"]["delta"] < 0
        and report["geometry"]["volume_mm3"]["after"]
        < report["geometry"]["volume_mm3"]["before"]
    )
    assert [h["after"]["diameter_mm"] for h in report["geometry"]["holes"]] == [
        10.0
    ] * 4
    assert (
        view["report_hash"] == report["report_hash"]
        and view["base_revision_id"] == revisions(api, project)[0]["id"]
    )
    # source untouched until promotion
    assert len(revisions(api, project)) == 1
    rid = revisions(api, project)[0]["id"]
    assert (
        api.client.get(
            f"{V1}/projects/{project}/documents/plate/revisions/{rid}/download"
        ).content
        == base
    )


def test_unknown_downstream_is_not_analyzed_never_none(world):
    api, project, *_ = world
    downstream = {
        d["kind"]: d for d in change(api, project).json()["report"]["downstream"]
    }
    assert downstream["features"]["status"] == "analyzed"
    for kind in ("assemblies", "drawings", "exports", "references_in_other_documents"):
        assert (
            downstream[kind]["status"] == "not_analyzed" and downstream[kind]["reason"]
        )


def test_approve_applies_a_new_revision_linked_to_the_change(world):
    api, project, _, base = world
    view = change(api, project).json()
    done = approve(api, project, view)
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["status"] == "applied" and body["decided_by"] == api.user_id
    revs = revisions(api, project)
    assert [r["number"] for r in revs] == [1, 2] and body["result_revision_id"] == revs[
        1
    ]["id"]
    assert (
        revs[1]["change_request_id"] == view["id"]
        and revs[1]["parent_revision_id"] == revs[0]["id"]
    )
    assert revs[1]["kind"] == "promote" and revs[1]["validation_status"] == "pass"
    first = api.client.get(
        f"{V1}/projects/{project}/documents/plate/revisions/{revs[0]['id']}/download"
    ).content
    assert first == base and hashlib.sha256(first).hexdigest() == revs[0]["sha256"]
    assert (
        api.client.get(
            f"{V1}/projects/{project}/documents/plate/revisions/{revs[1]['id']}/download"
        ).content
        != base
    )
    again = approve(api, project, view)
    assert (
        again.status_code == 400
        and again.json()["error"]["code"] == "INVALID_OPERATION"
    )
    assert len(revisions(api, project)) == 2


@pytest.mark.parametrize("hash_value", ["sha256:" + "0" * 64, "short-but-8chars"])
def test_approval_must_carry_the_reviewed_report_hash(world, hash_value):
    api, project, *_ = world
    view = change(api, project).json()
    refused = approve(api, project, view, report_hash=hash_value)
    assert (
        refused.status_code == 409
        and refused.json()["error"]["code"] == "APPROVAL_REQUIRED"
    )
    assert (
        api.client.get(f"{V1}/projects/{project}/changes/{view['id']}").json()["status"]
        == "analyzed"
    )
    assert len(revisions(api, project)) == 1
    missing = api.client.post(
        f"{V1}/projects/{project}/changes/{view['id']}/approve", json={}
    )
    assert missing.status_code == 422


def test_a_change_that_breaks_the_model_is_failed_and_cannot_be_applied(world):
    api, project, adapter, _ = world
    adapter.fail_with = CADError(
        ErrorCode.GEOMETRY_VALIDATION_FAILED, "Geometry validation failed."
    )
    response = change(api, project, 200.0)
    assert response.status_code == 201
    view = response.json()
    assert view["status"] == "failed" and not view["approvable"]
    assert (
        view["report"]["outcome"] == "failed"
        and view["report"]["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
    )
    assert view["error"]["code"] == "GEOMETRY_VALIDATION_FAILED"
    refused = approve(api, project, view)
    assert (
        refused.status_code == 400
        and refused.json()["error"]["code"] == "INVALID_OPERATION"
    )
    assert len(revisions(api, project)) == 1


def test_unknown_parameter_is_failed_not_guessed(world):
    api, project, adapter, _ = world
    view = change(api, project, parameter="radius").json()
    assert view["status"] == "failed" and view["report"]["error"]["code"] == "NOT_FOUND"
    assert adapter.modifications == 0


def test_head_moved_since_analysis_makes_the_request_stale(world):
    api, project, *_ = world
    first, second = change(api, project, 10.0).json(), change(api, project, 12.0).json()
    assert approve(api, project, first).status_code == 200
    late = approve(api, project, second)
    assert late.status_code == 409 and late.json()["error"]["code"] == "CONFLICT"
    assert (
        api.client.get(f"{V1}/projects/{project}/changes/{second['id']}").json()[
            "status"
        ]
        == "stale"
    )
    assert len(revisions(api, project)) == 2


def test_a_second_run_that_disagrees_with_the_report_promotes_nothing(world):
    api, project, adapter, _ = world
    adapter.drift = (
        1.0  # the apply run measures a different diameter than the reviewed report
    )
    view = change(api, project, 10.0).json()
    refused = approve(api, project, view)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "CONFLICT"
    assert (
        api.client.get(f"{V1}/projects/{project}/changes/{view['id']}").json()["status"]
        == "stale"
    )
    assert len(revisions(api, project)) == 1


def test_reject_leaves_the_document_alone(world):
    api, project, *_ = world
    view = change(api, project).json()
    rejected = api.client.post(
        f"{V1}/projects/{project}/changes/{view['id']}/reject",
        json={"reason": "not now"},
    )
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert len(revisions(api, project)) == 1
    assert approve(api, project, view).status_code == 400


def test_idempotency_key_creates_one_request(world):
    api, project, *_ = world
    one = change(api, project, **{"Idempotency-Key": "k-1"})
    two = change(api, project, **{"Idempotency-Key": "k-1"})
    assert (
        one.status_code == 201
        and two.status_code == 200
        and two.headers["Idempotent-Replay"] == "true"
    )
    assert one.json()["id"] == two.json()["id"]
    assert len(api.client.get(f"{V1}/projects/{project}/changes").json()["items"]) == 1
    different = change(api, project, 12.0, **{"Idempotency-Key": "k-1"})
    assert different.status_code == 409


def test_list_and_get(world):
    api, project, *_ = world
    one = change(api, project, 10.0).json()
    change(api, project, 12.0)
    page = api.client.get(f"{V1}/projects/{project}/changes?limit=1").json()
    assert (
        len(page["items"]) == 1
        and page["next_cursor"]
        and "report" not in page["items"][0]
    )
    assert (
        api.client.get(f"{V1}/projects/{project}/changes/{one['id']}").json()["report"][
            "document"
        ]
        == "plate"
    )
    assert (
        api.client.get(f"{V1}/projects/{project}/changes/chg_missing").status_code
        == 404
    )


def test_roles_viewer_reads_but_cannot_create_or_decide(world):
    api, project, *_ = world
    view = change(api, project).json()
    viewer = api.add_member(project, "vera@example.test", "viewer")
    assert (
        viewer.get(f"{V1}/projects/{project}/changes/{view['id']}").status_code == 200
    )
    assert change(api, project, client=viewer).status_code == 403
    assert approve(api, project, view, client=viewer).status_code == 403
    reject = viewer.post(
        f"{V1}/projects/{project}/changes/{view['id']}/reject", json={}
    )
    assert reject.status_code == 403
    reviewer = api.add_member(project, "rita@example.test", "reviewer")
    assert (
        change(api, project, client=reviewer).status_code == 403
    )  # reviewers decide; engineers create
    assert approve(api, project, view, client=reviewer).status_code == 200
    assert len(revisions(api, project)) == 2


def test_other_organizations_see_nothing(world):
    api, project, *_ = world
    view = change(api, project).json()
    outsider = api.sign_in("mallory@example.test")
    assert (
        outsider.get(f"{V1}/projects/{project}/changes/{view['id']}").status_code == 404
    )
    assert outsider.get(f"{V1}/projects/{project}/changes").status_code == 404
    assert change(api, project, client=outsider).status_code == 404
    assert approve(api, project, view, client=outsider).status_code == 404


def test_invalid_input_and_missing_document(world):
    api, project, *_ = world
    bad_unit = api.client.post(
        f"{V1}/projects/{project}/changes",
        json={
            "document": "plate",
            "feature_id": "holes",
            "parameter": "diameter",
            "new_value": {"value": 10, "unit": "furlong"},
        },
    )
    assert bad_unit.status_code in (400, 422)
    missing = api.client.post(
        f"{V1}/projects/{project}/changes",
        json={
            "document": "nope",
            "feature_id": "holes",
            "parameter": "diameter",
            "new_value": {"value": 10, "unit": "mm"},
        },
    )
    assert (
        missing.status_code == 404
        and missing.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"
    )
    odd = api.client.post(
        f"{V1}/projects/{project}/changes",
        json={
            "document": "plate",
            "feature_id": "../x",
            "parameter": "diameter",
            "new_value": {"value": 10, "unit": "mm"},
        },
    )
    assert odd.status_code == 422


def test_every_step_is_audited(world):
    api, project, *_ = world
    view = change(api, project).json()
    approve(api, project, view)
    kinds = [
        a["kind"]
        for a in api.client.get(f"{V1}/projects/{project}/audit?limit=100").json()[
            "items"
        ]
    ]
    assert {"change.create", "change.approve", "change.apply"} <= set(kinds)


# ---- the agent intent through the API and the job worker ------------------------------------
REQUEST = "In document plate set the hole diameter to 10 mm."


def modify_script(parameter: str = "diameter") -> list[dict]:
    def field(name, value, unit, span):  # noqa: ANN001, ANN202
        return {"field": name, "value": value, "unit": unit, "source_span": span}

    return [
        {"intent": "modify_parameter", "confidence": 0.9, "reason": "test"},
        {
            "fields": [
                field("document_name", "plate", None, "plate"),
                field("parameter_name", parameter, None, parameter),
                field("new_value", 10, "mm", "10 mm"),
            ]
        },
    ]


def test_modify_request_pauses_on_the_impact_report_then_applies_a_linked_revision(
    world,
):
    api, project, adapter, base = world
    api.provider.queue(*modify_script())
    accepted = api.client.post(
        f"{V1}/projects/{project}/requests", json={"text": REQUEST}
    )
    assert accepted.status_code == 202, accepted.text
    rid = accepted.json()["id"]
    view = api.settle(project, rid)
    assert view["awaiting"] == "approval" and view["intent"] == "modify_parameter", view
    plan = api.client.get(f"{V1}/projects/{project}/requests/{rid}/plan").json()
    assert plan["policy"]["approval_required"] and plan["plan"]["risk"] == "modify"
    change = plan["plan"]["change"]
    assert (
        change["report"]["change"]["new_mm"] == 10.0
        and change["report"]["outcome"] == "ok"
    )
    assert (
        plan["plan_hash"] and len(revisions(api, project)) == 1
    )  # nothing applied yet
    listed = api.client.get(f"{V1}/projects/{project}/changes").json()["items"]
    assert [c["status"] for c in listed] == ["analyzed"] and listed[0]["id"] == change[
        "change_id"
    ]

    done = api.post_settled(project, rid, "approve")
    assert done["job_status"] == "completed", done
    revs = revisions(api, project)
    assert [r["number"] for r in revs] == [1, 2] and revs[1][
        "change_request_id"
    ] == change["change_id"]
    assert (
        done["report"]["change"]["status"] == "applied"
        and done["report"]["change"]["volume_delta_mm3"] < 0
    )
    assert done["revision"]["revision_id"] == revs[1]["id"]
    assert (
        api.client.get(f"{V1}/projects/{project}/changes/{change['change_id']}").json()[
            "status"
        ]
        == "applied"
    )
    assert (
        api.client.get(
            f"{V1}/projects/{project}/documents/plate/revisions/{revs[0]['id']}/download"
        ).content
        == base
    )


def test_modify_request_with_an_unknown_parameter_asks_and_lists_what_exists(world):
    api, project, *_ = world
    api.provider.queue(*modify_script("flange_radius"))
    rid = api.client.post(
        f"{V1}/projects/{project}/requests",
        json={"text": REQUEST.replace("hole diameter", "flange_radius")},
    ).json()["id"]
    view = api.settle(project, rid)
    assert view["awaiting"] == "clarification"
    question = view["questions"][0]
    assert (
        question["field"] == "parameter_name"
        and "holes_sketch.diameter (used by holes)" in question["choices"]
    )
    assert (
        api.client.get(f"{V1}/projects/{project}/changes").json()["items"] == []
    )  # nothing was created


def test_modify_request_rejected_leaves_the_document_alone(world):
    api, project, *_ = world
    api.provider.queue(*modify_script())
    rid = api.client.post(
        f"{V1}/projects/{project}/requests", json={"text": REQUEST}
    ).json()["id"]
    assert api.settle(project, rid)["awaiting"] == "approval"
    done = api.post_settled(project, rid, "reject")
    assert done["status"] == "rejected" and len(revisions(api, project)) == 1
    assert [
        c["status"]
        for c in api.client.get(f"{V1}/projects/{project}/changes").json()["items"]
    ] == ["rejected"]
