"""F14: authentication, roles, cross-project denial, tokens, local mode, rate limiting."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

import pytest
from api_support import V1, Api, fcstd_bytes
from sqlalchemy import select

from backend.app.auth import tokens
from backend.app.auth.service import AuthSettings
from backend.app.database.models import AuthEvent, AuthSession, User

PW = "correct horse battery"
PUBLIC = {
    ("get", "/api/v1/health"),
    ("get", "/health"),
    ("post", "/api/v1/auth/register"),
    ("post", "/api/v1/auth/login"),
    ("post", "/api/v1/auth/refresh"),
    ("post", "/api/v1/bridge/pair"),
}  # F19: the pairing code is the credential
BAD_REQ, BAD_JOB = "req_" + "0" * 32, "job_" + "0" * 32


def openapi_routes(api: Api) -> list[tuple[str, str]]:
    return [
        (m, p)
        for p, ops in api.app.openapi()["paths"].items()
        for m in ops
        if m in {"get", "post", "put", "delete", "patch"}
    ]


def fill(path: str, project: str) -> str:
    return (
        path.replace("{project_id}", project)
        .replace("{request_id}", BAD_REQ)
        .replace("{job_id}", BAD_JOB)
        .replace("{artifact_id}", "art_x")
        .replace("{revision_id}", "rev_x")
        .replace("{adapter_id}", "mock")
        .replace("{name}", "plate")
        .replace("{change_id}", "chg_x")
        .replace("{drawing_id}", "art_x")
        .replace("{document_id}", "art_x")
        .replace("{workflow_id}", "wf_x")
        .replace("{batch_id}", "bat_x")
        .replace("{rule_pack_id}", "art_x")
    )


BODIES = {
    "/settings/models": {},
    "/requests": {"text": "x"},
    "/drawing-sheets": {
        "standard": "ISO",
        "projection": "first_angle",
        "sheet": "A3",
        "views": [
            {
                "id": "top",
                "kind": "orthographic",
                "direction": "top",
                "show_hidden": False,
            }
        ],
    },
    "/layout": {"base_revision_id": "rev_x", "notes": ["x"]},
    "/jobs": {"text": "x"},
    "/clarifications": {"answers": {}},
    "/drawing-confirmations": {"confirmations": None},
    "/edit": {"answers": {"a": "b"}},
    "/export": {"format": "FCStd"},
    "/projects": {"name": "x"},
    "/rollback": {"confirm_name": "x"},
    "/members": {"email": "x@example.test", "role": "viewer"},
    "/changes": {
        "document": "plate",
        "feature_id": "holes",
        "parameter": "diameter",
        "new_value": {"value": 10, "unit": "mm"},
    },
    "/knowledge": {"note": "x"},
    "/rule-packs": {"note": "x"},
    "/search": {"query": "x"},
    "/deactivate": {},
    "/workflows": {"definition": {}},
    "/workflows/{workflow_id}": {"definition": {}},
    "/dry-run": {"values": {}},
    "/runs": {"values": {}},
    "/batches": {"workflow_id": "wf_x", "items": [{"values": {}}]},
    "{batch_id}/confirm": {"batch_hash": "x" * 8, "confirm_item_count": 1},
    "{job_id}/approve": {"plan_hash": "x" * 8},
    "{job_id}/reject": {},
    "/macro": {"values": {}},
    "{change_id}/approve": {"report_hash": "sha256:0000"},
    "{change_id}/reject": {"reason": "x"},
}


def body_for(path: str) -> dict | None:
    for suffix, body in BODIES.items():
        if path.endswith(suffix):
            return body
    return None


def events(api: Api, kind: str) -> list[AuthEvent]:
    with api.runtime.session_factory() as session:
        return list(session.scalars(select(AuthEvent).where(AuthEvent.kind == kind)))


# ---- every route -------------------------------------------------------------------------
def test_no_route_is_reachable_without_authentication(api: Api):
    anon = api.anonymous()
    project = api.project()
    checked = 0
    for method, path in openapi_routes(api):
        if (method, path) in PUBLIC:
            continue
        response = anon.request(
            method.upper(),
            fill(path, project),
            json=body_for(path) if method in ("post", "put") else None,
        )
        assert response.status_code in (401, 403), (
            method,
            path,
            response.status_code,
            response.text,
        )
        assert (
            response.json()["error"]["code"]
            in ("AUTHENTICATION_REQUIRED", "PERMISSION_DENIED")
            or "detail" in response.json()
        )
        checked += 1
    assert checked >= 25
    assert (
        anon.get("/api/v1/health").status_code == 200
        and anon.get("/health").status_code == 200
    )


def test_every_project_route_denies_another_organization(api: Api):
    """Two users in two organizations: bob cannot read or change anything of alice's project, on any route."""
    project = api.project()
    bob = api.sign_in("bob@example.test")
    seen = 0
    for method, path in openapi_routes(api):
        if "{project_id}" not in path:
            continue
        url = fill(path, project)
        if method == "post" and path.endswith("/import"):
            response = bob.post(
                url,
                content=fcstd_bytes(),
                headers={"Content-Type": "application/octet-stream"},
            )
        else:
            response = bob.request(
                method.upper(),
                url,
                json=body_for(path) if method in ("post", "put") else None,
            )
        assert response.status_code == 404, (
            method,
            path,
            response.status_code,
            response.text,
        )
        assert response.json()["error"]["code"] == "NOT_FOUND", (method, path)
        seen += 1
    assert seen >= 20
    assert bob.get(f"{V1}/projects").json()["items"] == []
    # nothing leaked into alice's data, and bob's own project is separate
    assert api.client.get(f"{V1}/projects/{project}").status_code == 200
    assert bob.post(f"{V1}/projects", json={"name": "bobs"}).status_code == 201


def test_owner_role_of_another_organization_does_not_bypass_membership(api: Api):
    project = api.project()
    bob = api.sign_in("bob@example.test")  # owner of his own organization
    assert bob.get(f"{V1}/auth/me").json()["organizations"][0]["role"] == "owner"
    assert bob.get(f"{V1}/projects/{project}/requests").status_code == 404


def test_websocket_of_another_organization_is_refused(api: Api):
    project = api.project()
    job = api.submit(project).json()["job_id"]
    bob = api.sign_in("bob@example.test")
    with bob.websocket_connect(f"{V1}/ws/jobs/{job}") as socket:
        message = socket.receive_json()
    assert message["error"]["code"] == "NOT_FOUND"


# ---- roles -------------------------------------------------------------------------------
def test_viewer_cannot_approve_reviewer_can_but_cannot_edit(api: Api):
    project = api.project()
    pending = api.to_approval(project)
    rid = pending["id"]
    viewer = api.add_member(project, "viewer@example.test", "viewer")
    reviewer = api.add_member(project, "reviewer@example.test", "reviewer")

    assert (
        viewer.get(f"{V1}/projects/{project}/requests/{rid}").status_code == 200
    )  # reads are allowed
    denied = viewer.post(f"{V1}/projects/{project}/requests/{rid}/approve", json={})
    assert (
        denied.status_code == 403
        and denied.json()["error"]["code"] == "PERMISSION_DENIED"
    )
    assert (
        viewer.post(
            f"{V1}/projects/{project}/requests/{rid}/reject", json={}
        ).status_code
        == 403
    )
    assert (
        viewer.post(f"{V1}/projects/{project}/requests", json={"text": "x"}).status_code
        == 403
    )
    assert (
        viewer.post(
            f"{V1}/projects/{project}/documents/p/import", content=fcstd_bytes()
        ).status_code
        == 403
    )

    edit = reviewer.post(
        f"{V1}/projects/{project}/requests/{rid}/edit",
        json={"answers": {"hole_diameter": "6 mm"}},
    )
    assert (
        edit.status_code == 403 and edit.json()["error"]["code"] == "PERMISSION_DENIED"
    )
    assert (
        reviewer.post(
            f"{V1}/projects/{project}/requests", json={"text": "x"}
        ).status_code
        == 403
    )
    assert (
        reviewer.post(
            f"{V1}/projects/{project}/jobs/{pending['job_id']}/cancel"
        ).status_code
        == 403
    )

    approved = reviewer.post(f"{V1}/projects/{project}/requests/{rid}/approve", json={})
    assert approved.status_code == 202, approved.text
    assert api.settle(project, rid)["status"] == "completed"
    # the audit trail names the denials
    denials = events(api, "permission_denied")
    assert {e.data["action"] for e in denials} >= {
        "request.approve",
        "request.edit",
        "request.create",
        "document.import",
    }
    assert all(e.user_id and e.on_project == project for e in denials)


def test_engineer_can_work_but_viewer_cannot_create_projects(api: Api):
    project = api.project()
    engineer = api.add_member(project, "eng@example.test", "engineer")
    assert (
        engineer.post(
            f"{V1}/projects/{project}/requests", json={"text": "x"}
        ).status_code
        == 202
    )
    # a viewer-only user of a foreign org cannot create projects there, but has his own personal org as well
    from backend.app.repositories import ProjectRepository

    viewer = api.add_member(project, "v@example.test", "viewer")
    org = api.client.get(f"{V1}/auth/me").json()["organizations"][0]["id"]
    viewer_id = viewer.get(f"{V1}/auth/me").json()["id"]
    with api.runtime.session_factory() as session:
        with pytest.raises(Exception) as caught:
            ProjectRepository(session, viewer_id).create(org, "nope")
    assert getattr(caught.value, "code", None).value == "PERMISSION_DENIED"


# ---- tokens ------------------------------------------------------------------------------
def test_expired_token_is_rejected(api: Api):
    claims = tokens.read_access_token(
        "t" * 48, api.client.headers["Authorization"].split()[1]
    )
    old = tokens.issue_access_token(
        "t" * 48, claims.user_id, claims.session_id, 60, now=time.time() - 7200
    )
    response = api.anonymous().get(
        f"{V1}/projects", headers={"Authorization": f"Bearer {old}"}
    )
    assert (
        response.status_code == 401
        and response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    )


def test_forged_or_malformed_tokens_are_rejected(api: Api):
    claims = tokens.read_access_token(
        "t" * 48, api.client.headers["Authorization"].split()[1]
    )
    forged = tokens.issue_access_token("w" * 48, claims.user_id, claims.session_id, 600)
    anon = api.anonymous()
    for value in (f"Bearer {forged}", "Bearer garbage", "Bearer ", "Basic abc", forged):
        assert (
            anon.get(f"{V1}/projects", headers={"Authorization": value}).status_code
            == 401
        ), value
    assert anon.get(f"{V1}/projects").status_code == 401


def test_logout_revokes_the_token_at_once(api: Api):
    user = api.sign_in("carol@example.test")
    assert user.get(f"{V1}/projects").status_code == 200
    assert user.post(f"{V1}/auth/logout").status_code == 204
    assert user.get(f"{V1}/projects").status_code == 401
    assert (
        user.post(
            f"{V1}/auth/refresh", json={"refresh_token": user.tokens["refresh_token"]}
        ).status_code
        == 401
    )  # type: ignore[attr-defined]  # the refresh token died with the session
    assert [e.kind for e in events(api, "logout")] == ["logout"]


def test_refresh_rotates_and_a_replayed_token_revokes_the_session(api: Api):
    user = api.sign_in("dave@example.test")
    first = user.tokens["refresh_token"]  # type: ignore[attr-defined]
    anon = api.anonymous()
    second = anon.post(f"{V1}/auth/refresh", json={"refresh_token": first})
    assert second.status_code == 200 and second.headers["cache-control"] == "no-store"
    pair = second.json()
    assert pair["refresh_token"] != first
    assert (
        anon.get(
            f"{V1}/projects",
            headers={"Authorization": f"Bearer {pair['access_token']}"},
        ).status_code
        == 200
    )
    replay = anon.post(
        f"{V1}/auth/refresh", json={"refresh_token": first}
    )  # the thief presents the old token
    assert replay.status_code == 401
    assert (
        anon.get(
            f"{V1}/projects",
            headers={"Authorization": f"Bearer {pair['access_token']}"},
        ).status_code
        == 401
    )
    assert (
        anon.post(
            f"{V1}/auth/refresh", json={"refresh_token": pair["refresh_token"]}
        ).status_code
        == 401
    )
    assert len(events(api, "refresh_reuse")) == 1


def test_expired_or_unknown_refresh_token_is_rejected(api: Api):
    user = api.sign_in("erin@example.test")
    with api.runtime.session_factory.begin() as session:
        row = session.scalars(
            select(AuthSession).join(User).where(User.email == "erin@example.test")
        ).one()
        row.expires_at = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    anon = api.anonymous()
    assert (
        anon.post(
            f"{V1}/auth/refresh", json={"refresh_token": user.tokens["refresh_token"]}
        ).status_code
        == 401
    )  # type: ignore[attr-defined]
    assert user.get(f"{V1}/projects").status_code == 401  # the session itself expired
    assert (
        anon.post(f"{V1}/auth/refresh", json={"refresh_token": "nope"}).status_code
        == 401
    )


def test_deleted_user_loses_access(api: Api):
    user = api.sign_in("frank@example.test")
    with api.runtime.session_factory.begin() as session:
        session.scalars(
            select(User).where(User.email == "frank@example.test")
        ).one().deleted_at = "2026-01-01T00:00:00+00:00"
    assert user.get(f"{V1}/projects").status_code == 401


# ---- accounts ----------------------------------------------------------------------------
def test_register_and_login_rules(api: Api):
    anon = api.anonymous()
    ok = anon.post(
        f"{V1}/auth/register",
        json={"email": "Gina@Example.test", "password": PW, "display_name": "Gina"},
    )
    assert ok.status_code == 201 and ok.json()["email"] == "gina@example.test"
    dup = anon.post(
        f"{V1}/auth/register", json={"email": "gina@example.test", "password": PW}
    )
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "CONFLICT"
    assert (
        anon.post(
            f"{V1}/auth/register", json={"email": "x@example.test", "password": "short"}
        ).status_code
        == 422
    )
    assert (
        anon.post(
            f"{V1}/auth/register", json={"email": "not-an-email", "password": PW}
        ).status_code
        == 422
    )
    wrong = anon.post(
        f"{V1}/auth/login",
        json={"email": "gina@example.test", "password": "wrong password"},
    )
    unknown = anon.post(
        f"{V1}/auth/login",
        json={"email": "nobody@example.test", "password": "wrong password"},
    )
    assert (
        wrong.status_code == unknown.status_code == 401
        and wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    )
    good = anon.post(
        f"{V1}/auth/login", json={"email": "gina@example.test", "password": PW}
    )
    assert good.status_code == 200 and good.headers["cache-control"] == "no-store"
    assert {"access_token", "refresh_token", "expires_in", "token_type"} <= set(
        good.json()
    )
    assert [e.kind for e in events(api, "login_failed")] == [
        "login_failed",
        "login_failed",
    ]
    assert len(events(api, "login")) >= 1


def test_registration_closed(tmp_path):
    api = Api(tmp_path)  # alice registered while open
    api.runtime._auth = None
    api.runtime.auth_settings = AuthSettings(
        secret="t" * 48, registration_open=False, rate_limit=1000
    )
    response = api.anonymous().post(
        f"{V1}/auth/register", json={"email": "late@example.test", "password": PW}
    )
    assert (
        response.status_code == 403
        and response.json()["error"]["code"] == "PERMISSION_DENIED"
    )
    api.runtime.close()


def test_me_lists_roles(api: Api):
    me = api.client.get(f"{V1}/auth/me").json()
    assert me["email"] == "alice@example.test" and me["mode"] == "required"
    assert [o["role"] for o in me["organizations"]] == ["owner"]


# ---- secrets -----------------------------------------------------------------------------
def test_passwords_and_tokens_never_reach_logs_or_storage(api: Api, caplog):
    caplog.set_level(logging.DEBUG)
    anon = api.anonymous()
    secret_pw = "Tr0ub4dor&3-very-secret"
    anon.post(
        f"{V1}/auth/register",
        json={"email": "heidi@example.test", "password": secret_pw},
    )
    anon.post(
        f"{V1}/auth/login",
        json={"email": "heidi@example.test", "password": "wrong-" + secret_pw},
    )
    pair = anon.post(
        f"{V1}/auth/login", json={"email": "heidi@example.test", "password": secret_pw}
    ).json()
    anon.post(f"{V1}/auth/refresh", json={"refresh_token": pair["refresh_token"]})
    anon.post(
        f"{V1}/auth/refresh", json={"refresh_token": pair["refresh_token"]}
    )  # replay
    anon.get(
        f"{V1}/projects", headers={"Authorization": f"Bearer {pair['access_token']}"}
    )
    anon.post(
        f"{V1}/auth/login", json={"email": "heidi@example.test"}
    )  # validation error must not echo the body
    blob = caplog.text
    for secret in (
        secret_pw,
        "wrong-" + secret_pw,
        pair["access_token"],
        pair["refresh_token"],
    ):
        assert secret not in blob
    with api.runtime.session_factory() as session:
        stored = " ".join(
            str(e.data) + str(e.client) for e in session.scalars(select(AuthEvent))
        )
        hashes = " ".join(
            (s.refresh_hash + str(s.previous_refresh_hash))
            for s in session.scalars(select(AuthSession))
        )
        password_hash = session.scalars(
            select(User.password_hash).where(User.email == "heidi@example.test")
        ).one()
    for secret in (secret_pw, pair["access_token"], pair["refresh_token"]):
        assert (
            secret not in stored
            and secret not in hashes
            and secret not in password_hash
        )
    assert password_hash.startswith("$argon2id$")
    invalid = anon.post(
        f"{V1}/auth/login",
        json={"email": "heidi@example.test", "password": secret_pw, "extra": 1},
    )
    assert invalid.status_code == 422 and secret_pw not in invalid.text


# ---- rate limiting -----------------------------------------------------------------------
def test_login_is_rate_limited(tmp_path):
    api = Api(tmp_path, auth_settings=AuthSettings(secret="t" * 48, rate_limit=1000))
    api.runtime._auth = None
    api.runtime.auth_settings = AuthSettings(
        secret="t" * 48, rate_limit=3, rate_window_seconds=60
    )
    anon = api.anonymous()
    codes = [
        anon.post(
            f"{V1}/auth/login",
            json={"email": "alice@example.test", "password": "bad bad bad bad"},
        ).status_code
        for _ in range(5)
    ]
    assert codes == [401, 401, 401, 429, 429]
    limited = anon.post(
        f"{V1}/auth/login", json={"email": "alice@example.test", "password": PW}
    )
    assert (
        limited.json()["error"]["code"] == "RATE_LIMITED"
        and limited.json()["error"]["retryable"] is True
    )
    assert events(api, "rate_limited")
    api.runtime.close()


def test_one_account_is_limited_across_addresses(tmp_path):
    api = Api(tmp_path)
    api.runtime._auth = None
    api.runtime.auth_settings = AuthSettings(
        secret="t" * 48, rate_limit=3, rate_window_seconds=60
    )
    codes = []
    for n in range(5):
        client = api.anonymous(client=(f"10.0.0.{n + 1}", 4000))
        codes.append(
            client.post(
                f"{V1}/auth/login",
                json={"email": "alice@example.test", "password": "bad bad bad bad"},
            ).status_code
        )
    assert codes == [401, 401, 401, 429, 429]
    api.runtime.close()


# ---- WebSocket ---------------------------------------------------------------------------
def test_websocket_requires_a_token(api: Api):
    project = api.project()
    job = api.submit(project).json()["job_id"]
    anon = api.anonymous()
    token = api.client.headers["Authorization"]
    with anon.websocket_connect(
        f"{V1}/ws/jobs/{job}", headers={"Authorization": token}
    ) as socket:  # header
        assert socket.receive_json()["job_id"] == job
    with anon.websocket_connect(f"{V1}/ws/jobs/{job}") as socket:  # first message
        socket.send_json({"token": token.split()[1]})
        assert socket.receive_json()["job_id"] == job
    with anon.websocket_connect(f"{V1}/ws/jobs/{job}") as socket:  # wrong token
        socket.send_json({"token": "bad"})
        assert socket.receive_json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    with anon.websocket_connect(
        f"{V1}/ws/jobs/{job}"
    ) as socket:  # not even a token field
        socket.send_json({"hello": 1})
        assert socket.receive_json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


# ---- local mode --------------------------------------------------------------------------
@pytest.fixture
def local(tmp_path):  # noqa: ANN201
    api = Api(tmp_path / "x", auth_mode="local")
    yield api
    api.runtime.close()


def test_local_mode_serves_loopback_without_a_token(local: Api):
    for host in ("127.0.0.1", "::1"):
        client = local.anonymous(client=(host, 5000))
        created = client.post(f"{V1}/projects", json={"name": "desk"})
        assert created.status_code == 201, created.text
        me = client.get(f"{V1}/auth/me").json()
        assert me["id"] == "usr_local" and me["mode"] == "local"
    assert (
        local.anonymous(client=("127.0.0.1", 5000)).get("/operations").status_code
        == 200
    )  # legacy routes: local mode only


def test_local_mode_refuses_other_machines(local: Api):
    for host in ("10.1.2.3", "192.168.0.9", "8.8.8.8"):
        remote = local.anonymous(client=(host, 5000))
        response = remote.get(f"{V1}/projects")
        assert (
            response.status_code == 403
            and response.json()["error"]["code"] == "PERMISSION_DENIED"
        )
        assert remote.get("/operations").status_code == 403
        spoof = remote.get(
            f"{V1}/projects",
            headers={
                "X-Forwarded-For": "127.0.0.1",
                "Host": "localhost",
                "Forwarded": "for=127.0.0.1",
            },
        )
        assert spoof.status_code == 403
    assert events(local, "local_mode_refused")
    # health stays open
    assert (
        local.anonymous(client=("10.1.2.3", 1)).get(f"{V1}/health").status_code == 200
    )


def test_local_mode_websocket_refuses_other_machines(local: Api):
    project = (
        local.anonymous(client=("127.0.0.1", 5000))
        .post(f"{V1}/projects", json={"name": "d"})
        .json()["id"]
    )
    local.provider.queue(*__import__("api_support").flagship_script())
    job = (
        local.anonymous(client=("127.0.0.1", 5000))
        .post(f"{V1}/projects/{project}/requests", json={"text": "x"})
        .json()["job_id"]
    )
    with local.anonymous(client=("10.1.2.3", 5000)).websocket_connect(
        f"{V1}/ws/jobs/{job}"
    ) as socket:
        assert socket.receive_json()["error"]["code"] == "PERMISSION_DENIED"
    with local.anonymous(client=("127.0.0.1", 5000)).websocket_connect(
        f"{V1}/ws/jobs/{job}"
    ) as socket:
        assert socket.receive_json()["job_id"] == job


def test_required_mode_has_no_local_user_and_ignores_loopback(api: Api):
    with api.runtime.session_factory() as session:
        assert session.get(User, "usr_local") is None
    assert (
        api.anonymous(client=("127.0.0.1", 5000)).get(f"{V1}/projects").status_code
        == 401
    )
    assert (
        api.anonymous(client=("127.0.0.1", 5000)).get("/operations").status_code == 403
    )


def test_environment_selects_the_mode(tmp_path, monkeypatch):
    from backend.app.core.runtime import runtime_from_environment

    monkeypatch.setenv(
        "CADSTUDIO_DATABASE_URL", f"sqlite:///{(tmp_path / 'e.sqlite3').as_posix()}"
    )
    monkeypatch.setenv("CADSTUDIO_API_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.delenv("CADSTUDIO_AUTH_SECRET", raising=False)
    monkeypatch.delenv("CADSTUDIO_AUTH_MODE", raising=False)
    runtime = runtime_from_environment()
    assert runtime.auth_mode == "required"
    with runtime.session_factory() as session:
        assert session.get(User, "usr_local") is None
    secret_file = tmp_path / "ws" / "auth_secret"
    assert secret_file.is_file() and len(secret_file.read_text()) >= 48
    assert oct(secret_file.stat().st_mode & 0o777) == "0o600"
    assert (
        runtime_from_environment().auth_settings.secret
        == secret_file.read_text().strip()
    )  # stable across restarts
    monkeypatch.setenv("CADSTUDIO_AUTH_MODE", "local")
    local_runtime = runtime_from_environment()
    assert local_runtime.auth_mode == "local"
    with local_runtime.session_factory() as session:
        assert session.get(User, "usr_local") is not None
    runtime.close()
    local_runtime.close()
