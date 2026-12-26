"""F58: an assistant can propose, answer and read. Nothing else, on any route, also on routes added later."""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from api_support import ANSWERS, FLAGSHIP, V1, Api, flagship_script  # noqa: E402
from changes_chat import Chat  # noqa: E402
from parts_support import PartMock, saved_sizes  # noqa: E402
from test_auth import BODIES, PUBLIC, fill, openapi_routes  # noqa: E402

from backend.app.auth import permissions  # noqa: E402
from backend.app.auth.assistants import (  # noqa: E402
    ASSISTANT_ROUTES,
    AssistantTokenService,
)
from backend.app.auth.permissions import Action, AssistantGrant, Role  # noqa: E402
from backend.app.database.models import (  # noqa: E402
    AssistantToken,
    AuditLog,
    AuthEvent,
    Membership,
    Organization,
    Project,
)
from backend.app.repositories import ProjectRepository  # noqa: E402
from common.errors import CADError, ErrorCode  # noqa: E402
from common.logging import redact  # noqa: E402
from llm_gateway import FakeProvider  # noqa: E402

LISTED = {
    "project.read",
    "document.read",
    "request.read",
    "request.create",
    "request.clarify",
    "job.read",
}


@pytest.fixture
def api(tmp_path: Path):  # noqa: ANN201
    instance = Api(tmp_path)
    yield instance
    instance.runtime.close()


def token_for(api: Api, name: str = "Claude Desktop", client=None):  # noqa: ANN001, ANN201
    created = (client or api.client).post(f"{V1}/assistant-tokens", json={"name": name})
    assert created.status_code == 201, created.text
    return created.json()


def assistant(api: Api, token: str):  # noqa: ANN201
    client = api.anonymous()
    client.headers["Authorization"] = f"Bearer {token}"
    return client


def events(api: Api, kind: str) -> list[AuthEvent]:
    with api.runtime.session_factory() as session:
        return list(session.scalars(select(AuthEvent).where(AuthEvent.kind == kind)))


def propose(api: Api, helper, project: str, **body):  # noqa: ANN001, ANN201, ANN003
    api.provider.queue(*flagship_script())
    return helper.post(
        f"{V1}/projects/{project}/requests", json={"text": FLAGSHIP, **body}
    )


def to_plan(api: Api, helper, project: str) -> dict:  # noqa: ANN001
    """The assistant proposes and answers; the request then waits for a person."""
    rid = propose(api, helper, project).json()["id"]
    assert api.settle(project, rid)["awaiting"] == "clarification"
    answered = helper.post(
        f"{V1}/projects/{project}/requests/{rid}/clarifications",
        json={"answers": ANSWERS},
    )
    assert answered.status_code == 202, answered.text
    return api.settle(project, rid)


# ---- the action list -----------------------------------------------------------------------
@pytest.mark.parametrize("action", list(Action))
def test_every_action_against_an_assistant_of_an_owner(api: Api, action: Action):
    project = api.project()
    with api.runtime.session_factory() as session:
        org = session.get(Project, project).organization_id
        grant = AssistantGrant("ast_x", "x", api.user_id, org)
        repo = ProjectRepository(session, api.user_id, grant)
        if action.value in LISTED:
            assert repo.scope_for(project, action).project_id == project
        else:
            with pytest.raises(CADError) as refused:
                repo.scope_for(project, action)
            assert refused.value.code is ErrorCode.PERMISSION_DENIED
        assert ProjectRepository(session, api.user_id).scope_for(project, action)


def test_the_role_of_the_user_still_counts(api: Api):
    project = api.project()
    viewer = api.add_member(project, "v@example.test", Role.VIEWER.value)
    with api.runtime.session_factory() as session:
        org = session.get(Project, project).organization_id
    created = viewer.post(
        f"{V1}/assistant-tokens", json={"name": "a", "organization_id": org}
    )
    helper = assistant(api, created.json()["token"])
    assert helper.get(f"{V1}/projects/{project}").status_code == 200
    refused = helper.post(f"{V1}/projects/{project}/requests", json={"text": "x"})
    assert refused.status_code == 403


# ---- the route list --------------------------------------------------------------------------
def test_every_other_route_is_refused(api: Api):
    """Reads the routes from the app, so a new route is refused until someone allows it here and there."""
    project = api.project()
    helper = assistant(api, token_for(api)["token"])
    allowed, refused = set(), 0
    for method, path in openapi_routes(api):
        if (method, path) in PUBLIC:
            continue
        url = fill(path, project).replace("{token_id}", "ast_x")
        url = url.replace("{device_id}", "d").replace("{user_id}", "u")
        body = next((b for s, b in BODIES.items() if path.endswith(s)), {})
        response = helper.request(
            method.upper(), url, json=body if method != "get" else None
        )
        if response.status_code != 403:
            generic = path
            for part in ("project_id", "name", "request_id", "job_id"):
                generic = generic.replace(f"{{{part}}}", "{id}")
            allowed.add((method.upper(), generic))
            continue
        if path.startswith("/api/v1"):
            assert response.json()["error"]["code"] == "PERMISSION_DENIED", path
        refused += 1
    assert allowed == set(ASSISTANT_ROUTES)
    assert refused > 60


def test_nothing_that_decides_is_on_the_list():
    posts = {p.rsplit("/", 1)[1] for m, p in ASSISTANT_ROUTES if m != "GET"}
    assert posts == {"requests", "clarifications"}


def test_each_allowed_route_also_checks_the_action(api: Api, monkeypatch):
    """With an empty action list every allowed route is refused: no service forgets who is calling."""
    project = api.project()
    helper = assistant(api, token_for(api)["token"])
    monkeypatch.setattr(
        "backend.app.repositories.projects.ASSISTANT_ACTIONS", frozenset()
    )
    for method, path in ASSISTANT_ROUTES - {("GET", "/api/v1/projects")}:
        url = path.replace("{id}", project, 1).replace("{id}", "req_" + "0" * 32)
        url = url.replace("/jobs/req_", "/jobs/job_")
        body = {"text": "x"} if path.endswith("/requests") else {"answers": {}}
        response = helper.request(method, url, json=body if method == "POST" else None)
        assert response.status_code == 403, (method, path, response.text)


def test_odd_spellings_of_a_path_do_not_pass(api: Api):
    project = api.project()
    helper = assistant(api, token_for(api)["token"])
    base = f"{V1}/projects/{project}"
    for method, url in (
        ("HEAD", f"{V1}/projects"),
        ("POST", f"{base}/requests/x%2Fapprove"),
        ("GET", f"{base}/documents/a/revisions/diff"),
        ("GET", f"{base}/documents/a%0A/export"),
        ("POST", f"{base}//requests"),
    ):
        response = helper.request(method, url, json={} if method == "POST" else None)
        assert response.status_code >= 400, (method, url)


def test_the_websocket_is_refused(api: Api):
    project = api.project()
    job = api.submit(project).json()["job_id"]
    token = token_for(api)["token"]
    with api.anonymous().websocket_connect(f"{V1}/ws/jobs/{job}") as socket:
        socket.send_json({"token": token})
        assert socket.receive_json()["error"]["code"] == "PERMISSION_DENIED"


# ---- the flow -----------------------------------------------------------------------------------
def test_an_assistant_proposes_and_a_person_approves(api: Api):
    project = api.project()
    made = token_for(api)
    helper = assistant(api, made["token"])
    view = to_plan(api, helper, project)
    base = f"{V1}/projects/{project}/requests/{view['id']}"
    assert view["awaiting"] == "approval"
    who = {"kind": "assistant", "id": made["id"], "name": "Claude Desktop"}
    assert view["proposed_by"] == who == helper.get(base).json()["proposed_by"]
    assert api.client.get(f"{V1}/projects/{project}/requests").json()["items"][0]["proposed_by"] == who  # fmt: skip
    assert "assistant" in " ".join(view["approval"]["policy"]["reasons"])
    for decision, body in (
        ("approve", {"plan_hash": view["approval"]["plan_hash"]}),
        ("edit", {"answers": {"plate_length": "10 mm"}}),
        ("reject", {}),
        ("drawing-confirmations", {"confirmations": None}),
    ):
        assert helper.post(f"{base}/{decision}", json=body).status_code == 403
    assert helper.get(base).json()["awaiting"] == "approval"
    documents = f"{V1}/projects/{project}/documents"
    assert helper.get(documents).json()["items"] == []
    done = api.post_settled(project, view["id"], "approve")
    assert done["job_status"] == "completed"
    assert helper.get(base).json()["report"]["approval"] == "approved"
    with api.runtime.session_factory() as session:
        kinds = set(session.scalars(select(AuditLog.kind)))
    assert {"request_proposed", "assistant_answered"} <= kinds


def test_a_person_edits_and_it_still_waits_with_auto_run_on(api: Api, monkeypatch):
    from backend.app.services import agent_graph

    real = agent_graph.build_execution_deps
    monkeypatch.setattr(
        agent_graph,
        "build_execution_deps",
        lambda *a, **k: agent_graph.replace(real(*a, **k), auto_run_low_risk=True),
    )
    project = api.project()
    # A person's request runs by itself with this setting ...
    mine = api.submit_settled(project)
    mine = api.post_settled(project, mine["id"], "clarifications", {"answers": ANSWERS})
    assert mine["job_status"] == "completed" and mine["proposed_by"] is None
    # ... an assistant's never does.
    view = to_plan(api, assistant(api, token_for(api)["token"]), project)
    assert view["awaiting"] == "approval"
    edited = api.post_settled(
        project, view["id"], "edit", {"answers": {"plate_length": "130 mm"}}
    )
    assert edited["awaiting"] == "approval"


def test_a_proposal_outlives_its_token_and_still_waits_for_an_approval(api: Api):
    """The approval at the end is made with a user account. That it is a human who uses it is not shown here."""
    project = api.project()
    made = token_for(api)
    helper = assistant(api, made["token"])
    view = to_plan(api, helper, project)
    base = f"{V1}/projects/{project}/requests/{view['id']}"
    plan = {"plan_hash": view["approval"]["plan_hash"]}
    assert view["awaiting"] == "approval"

    revoked = api.client.delete(f"{V1}/assistant-tokens/{made['id']}")
    assert revoked.status_code == 204
    assert helper.post(f"{base}/approve", json=plan).status_code in (401, 403)
    after = api.settle(project, view["id"])
    assert after["awaiting"] == "approval" and after["job_status"] == "approval_required"  # fmt: skip
    assert after["approval"]["plan_hash"] == view["approval"]["plan_hash"]
    assert after["proposed_by"]["id"] == made["id"]
    documents = f"{V1}/projects/{project}/documents"
    assert api.client.get(documents).json()["items"] == []

    done = api.post_settled(project, view["id"], "approve", plan)
    assert done["job_status"] == "completed" and done["error"] is None


def test_a_change_of_an_existing_part_waits_and_changes_nothing_before(
    tmp_path: Path, monkeypatch
):
    from backend.app.services import agent_graph

    real = agent_graph.build_execution_deps
    api = Api(tmp_path, adapter=PartMock(tmp_path / "exports"))
    try:
        project = api.project()
        chat = Chat(api, project)
        box = chat.make()
        monkeypatch.setattr(  # also with the setting that lets a low-risk plan of a person run by itself
            agent_graph,
            "build_execution_deps",
            lambda *a, **k: agent_graph.replace(real(*a, **k), auto_run_low_risk=True),
        )
        documents = f"{V1}/projects/{project}/documents"
        content, revisions = chat.file(box), chat.revisions(box)
        listed = api.client.get(documents).json()
        assert saved_sizes(content) == [100, 60, 30] and len(revisions) == 1

        fields = (
            ("document_name", box, None, box),
            ("parameter_name", "box_length", None, "box_length"),
            ("new_value", 120.0, "mm", "120 mm"),
        )
        names = ("field", "value", "unit", "source_span")
        api.provider = FakeProvider(
            [
                {"intent": "modify_parameter", "confidence": 1.0, "reason": "test"},
                {"fields": [dict(zip(names, f, strict=True)) for f in fields]},
            ]
        )
        helper = assistant(api, token_for(api)["token"])
        sent = helper.post(
            f"{V1}/projects/{project}/requests",
            json={"text": f"In document {box} set box_length to 120 mm."},
        )
        assert sent.status_code == 202, sent.text
        view = api.settle(project, sent.json()["id"])
        assert view["awaiting"] == "approval", (view["questions"], view["error"])
        assert view["proposed_by"]["name"] == "Claude Desktop"
        assert view["approval"]["plan"]["document_name"] == box

        def nothing_changed() -> None:
            assert chat.file(box) == content
            assert chat.revisions(box) == revisions
            assert api.client.get(documents).json() == listed

        nothing_changed()
        base = f"{V1}/projects/{project}/requests/{view['id']}"
        plan = {"plan_hash": view["approval"]["plan_hash"]}
        assert helper.post(f"{base}/approve", json=plan).status_code == 403
        (change,) = chat.changes()
        direct = f"{V1}/projects/{project}/changes/{change['id']}/approve"
        assert helper.post(direct, json={"report_hash": "x" * 16}).status_code == 403
        assert api.settle(project, view["id"])["awaiting"] == "approval"
        nothing_changed()

        done = chat.approve(
            view
        )  # with a user account: now the same plan does change it
        assert done["error"] is None and saved_sizes(chat.file(box)) == [120, 60, 30]
        assert [r["number"] for r in chat.revisions(box)] == [1, 2]
    finally:
        api.runtime.close()


def test_answers_only_to_its_own_requests(api: Api):
    project = api.project()
    first = assistant(api, token_for(api, "one")["token"])
    second = assistant(api, token_for(api, "two")["token"])
    person = api.submit_settled(project)["id"]
    other = propose(api, first, project).json()["id"]
    api.settle(project, other)
    for rid in (person, other):
        for answers in (ANSWERS, None):
            response = second.post(
                f"{V1}/projects/{project}/requests/{rid}/clarifications",
                json={"answers": answers},
            )
            assert response.status_code == 403
        assert api.settle(project, rid)["awaiting"] == "clarification"


def test_cannot_enter_a_conversation_or_choose_another_cad_system(api: Api):
    project = api.project()
    helper = assistant(api, token_for(api)["token"])
    conversation = api.submit_settled(project)["conversation_id"]
    for body in (
        {"conversation_id": conversation},
        {"drawing_id": "art_x"},
        {"adapter_id": "onshape"},
        {"adapter_id": "bridge"},
    ):
        response = helper.post(
            f"{V1}/projects/{project}/requests", json={"text": "x", **body}
        )
        assert response.status_code == 403, body
    assert propose(api, helper, project, adapter_id="mock").status_code == 202


# ---- the token -----------------------------------------------------------------------------------
def test_shown_once_and_stored_as_a_hash(api: Api):
    made = token_for(api)
    listed = api.client.get(f"{V1}/assistant-tokens").json()["items"]
    assert made["token"].startswith("cas_") and "token" not in listed[0]
    assert listed[0]["status"] == "active" and listed[0]["last_used_at"] is None
    with api.runtime.session_factory() as session:
        row = session.get(AssistantToken, made["id"])
        assert made["token"] not in str(vars(row))
        assert made["token"] not in str([e.data for e in session.scalars(select(AuthEvent))])  # fmt: skip
    assert made["token"] not in str(redact({"text": f"use {made['token']} here"}))


def test_expired_revoked_unknown_and_foreign(api: Api):
    revoked, live = token_for(api, "gone"), token_for(api, "live")
    bob = api.sign_in("bob@example.test")
    assert bob.get(f"{V1}/assistant-tokens").json()["items"] == []
    assert bob.delete(f"{V1}/assistant-tokens/{live['id']}").status_code == 404
    for _ in range(2):
        assert api.client.delete(f"{V1}/assistant-tokens/{revoked['id']}").status_code == 204  # fmt: skip
    for token in (revoked["token"], "cas_unknown"):
        assert assistant(api, token).get(f"{V1}/projects").status_code == 401
    helper = assistant(api, live["token"])
    assert helper.get(f"{V1}/projects").status_code == 200
    service = api.runtime.assistants()
    service.clock = lambda: datetime.now(UTC) + timedelta(days=90, seconds=1)
    assert helper.get(f"{V1}/projects").status_code == 401
    reasons = [e.data["reason"] for e in events(api, "assistant_token_rejected")]
    assert reasons == ["revoked", "unknown", "expired"]
    assert len(events(api, "assistant_token_revoked")) == 1
    assert len(events(api, "assistant_token_created")) == 2


def test_refusals_are_in_the_audit_log(api: Api):
    made = token_for(api)
    assistant(api, made["token"]).get(f"{V1}/organization")
    event = events(api, "permission_denied")[-1]
    assert event.data["assistant_id"] == made["id"]
    assert event.data["path"] == "/api/v1/organization"


def test_failed_tokens_are_limited(api: Api):
    api.runtime._assistants = AssistantTokenService(
        api.runtime.session_factory, failures=2
    )
    bad = assistant(api, "cas_bad")
    codes = [bad.get(f"{V1}/projects").status_code for _ in range(4)]
    assert codes == [401, 401, 429, 429]
    assert len(events(api, "assistant_token_rejected")) == 2
    good = assistant(api, token_for(api)["token"])
    assert good.get(f"{V1}/projects").status_code == 200


def test_a_user_who_lost_the_project_and_another_organization(api: Api):
    project = api.project()
    bob = api.add_member(project, "bob@example.test", Role.ENGINEER.value)
    own = bob.post(f"{V1}/projects", json={"name": "bobs"}).json()["id"]
    with api.runtime.session_factory() as session:
        org = session.get(Project, project).organization_id
    body = {"name": "a", "organization_id": org}
    helper = assistant(
        api, bob.post(f"{V1}/assistant-tokens", json=body).json()["token"]
    )
    # One organization per token: not the other project of the same person.
    assert [p["id"] for p in helper.get(f"{V1}/projects").json()["items"]] == [project]
    assert helper.get(f"{V1}/projects/{own}").status_code == 404
    with api.runtime.session_factory.begin() as session:
        session.delete(
            session.scalars(
                select(Membership).where(
                    Membership.organization_id == org,
                    Membership.user_id != api.user_id,
                )
            ).one()
        )
    assert helper.get(f"{V1}/projects").json()["items"] == []
    assert helper.get(f"{V1}/projects/{project}").status_code == 404
    with api.runtime.session_factory.begin() as session:
        session.add(Organization(id="org_other", name="o"))
    body["organization_id"] = "org_other"
    assert bob.post(f"{V1}/assistant-tokens", json=body).status_code == 404


def test_bad_names(api: Api):
    for name in ("", "   ", "a\u202eb", "x" * 81):
        response = api.client.post(f"{V1}/assistant-tokens", json={"name": name})
        assert response.status_code == 422, name


def test_local_mode_has_no_assistants(tmp_path: Path):
    api = Api(tmp_path, auth_mode="local")
    try:
        assert api.client.get(f"{V1}/projects").status_code == 200
        created = api.client.post(f"{V1}/assistant-tokens", json={"name": "a"})
        assert created.json()["error"]["code"] == "INVALID_OPERATION"
        # A token of an earlier start in the other mode must not become the local owner.
        api.client.headers["Authorization"] = "Bearer cas_anything"
        assert api.client.get(f"{V1}/projects").status_code == 403
    finally:
        api.runtime.close()


def test_the_list_is_the_one_in_the_spec():
    assert {a.value for a in permissions.ASSISTANT_ACTIONS} == LISTED
