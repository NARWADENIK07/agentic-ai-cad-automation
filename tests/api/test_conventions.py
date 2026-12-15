"""F12: C11 conventions: error envelope, correlation id, idempotency."""

from __future__ import annotations

from api_support import FLAGSHIP, V1, Api, flagship_script

from common.errors import ErrorCode

BAD = "req_" + "0" * 32
JOB = "job_" + "0" * 32
ENVELOPE_KEYS = {"code", "message", "correlation_id", "retryable"}


def routes(project: str) -> list[tuple[str, str, dict | None, int]]:
    """(method, path, json body, expected status) for failing calls, one or more per route family."""
    p = f"{V1}/projects/{project}"
    return [
        ("GET", f"{V1}/nothing-here", None, 404),
        ("PUT", f"{V1}/health", None, 405),
        ("GET", f"{V1}/projects/proj_{'0' * 32}", None, 404),
        ("POST", f"{V1}/projects", {}, 422),
        ("POST", f"{V1}/projects", {"name": "x", "surprise": 1}, 422),
        ("GET", f"{V1}/projects?limit=0", None, 422),
        ("GET", f"{V1}/projects?limit=100000", None, 422),
        ("GET", f"{V1}/adapters/nope/capabilities", None, 404),
        ("GET", f"{p}/documents/missing", None, 404),
        ("GET", f"{p}/documents/missing/revisions", None, 404),
        ("GET", f"{p}/documents/missing/inspect", None, 404),
        ("GET", f"{p}/documents/bad.name", None, 422),
        ("POST", f"{p}/documents/missing/export", {"format": "FCStd"}, 404),
        (
            "POST",
            f"{p}/documents/missing/export",
            {"format": "STL"},
            404,
        ),  # F22: STL is a real format now
        ("POST", f"{p}/documents/missing/export", {"format": "OBJ"}, 422),
        ("GET", f"{p}/documents/missing/exports/art_{'0' * 32}/download", None, 404),
        ("POST", f"{p}/requests", {"text": ""}, 422),
        ("POST", f"{p}/requests", {"text": "x", "adapter_id": "nope"}, 404),
        ("GET", f"{p}/requests/{BAD}", None, 404),
        ("GET", f"{p}/requests/not-an-id", None, 422),
        ("POST", f"{p}/requests/{BAD}/clarifications", {"answers": {}}, 404),
        ("POST", f"{p}/requests/{BAD}/approve", {}, 404),
        ("POST", f"{p}/requests/{BAD}/reject", {}, 404),
        ("POST", f"{p}/requests/{BAD}/edit", {"answers": {}}, 422),
        ("GET", f"{p}/requests/{BAD}/artifacts/art_x/download", None, 404),
        ("POST", f"{p}/jobs", {"text": "x", "adapter_id": "nope"}, 404),
        ("GET", f"{p}/jobs/{JOB}", None, 404),
        ("GET", f"{p}/jobs/{JOB}/events", None, 404),
        ("GET", f"{p}/knowledge/art_{'0' * 32}", None, 404),
        ("GET", f"{p}/knowledge/art_{'0' * 32}/chunks", None, 404),
        ("DELETE", f"{p}/knowledge/art_{'0' * 32}", None, 404),
        ("POST", f"{p}/knowledge/search", {"query": ""}, 422),
        ("POST", f"{p}/knowledge/search", {"query": "x", "k": 99}, 422),
        ("POST", f"{p}/knowledge/search", {"query": "x", "extra": 1}, 422),
        ("POST", f"{p}/rule-packs/art_{'0' * 32}/deactivate", None, 404),
    ]


def test_every_error_response_matches_the_envelope(api: Api, tmp_path):
    project = api.project()
    for method, path, body, status in routes(project):
        response = api.client.request(method, path, json=body)
        assert response.status_code == status, (method, path, response.text)
        payload = response.json()
        assert set(payload) == {"error"} and set(payload["error"]) == ENVELOPE_KEYS, (
            method,
            path,
            payload,
        )
        assert payload["error"]["code"] in {c.value for c in ErrorCode}
        assert (
            payload["error"]["correlation_id"] == response.headers["x-correlation-id"]
        )
        assert isinstance(payload["error"]["retryable"], bool)
        assert str(tmp_path) not in response.text and "Traceback" not in response.text


def test_unknown_project_and_foreign_project_ids_look_the_same(api: Api):
    response = api.client.get(f"{V1}/projects/proj_{'1' * 32}/requests")
    assert (
        response.status_code == 404 and response.json()["error"]["code"] == "NOT_FOUND"
    )


def test_validation_errors_do_not_echo_submitted_values(api: Api):
    response = api.client.post(
        f"{V1}/projects",
        json={"name": "ok", "description": "x" * 5000, "secret": "hunter2"},
    )
    assert response.status_code == 422 and "hunter2" not in response.text


def test_unexpected_errors_are_a_safe_500(api: Api, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("secret detail /etc/passwd")

    monkeypatch.setattr("backend.app.services.projects.ProjectService.list", boom)
    response = api.client.get(f"{V1}/projects")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in response.text and "passwd" not in response.text


def test_correlation_id_is_echoed_or_generated(api: Api):
    ok = api.client.get(
        f"{V1}/health", headers={"X-Correlation-ID": "client-abc-12345"}
    )
    assert ok.headers["x-correlation-id"] == "client-abc-12345"
    bad = api.client.get(
        f"{V1}/health", headers={"X-Correlation-ID": "bad value\twith spaces"}
    )
    assert (
        bad.headers["x-correlation-id"] != "bad value\twith spaces"
        and len(bad.headers["x-correlation-id"]) == 36
    )
    err = api.client.get(
        f"{V1}/nothing", headers={"X-Correlation-ID": "client-abc-12345"}
    )
    assert err.json()["error"]["correlation_id"] == "client-abc-12345"


def test_idempotency_key_returns_the_same_request(api: Api):
    project = api.project()
    first = api.submit(project, **{"Idempotency-Key": "k-1"})
    assert first.status_code == 202
    second = api.submit(
        project, script=False, **{"Idempotency-Key": "k-1"}
    )  # no script left: a rerun would fail
    assert second.status_code == 200 and second.headers["idempotent-replay"] == "true"
    assert second.json()["id"] == first.json()["id"]
    assert len(api.client.get(f"{V1}/projects/{project}/requests").json()["items"]) == 1
    api.settle(
        project, first.json()["id"]
    )  # the worker consumes the script in the background; wait for it
    assert api.provider.remaining == 0


def test_idempotency_key_with_another_body_is_a_conflict(api: Api):
    project = api.project()
    api.submit(project, **{"Idempotency-Key": "k-2"})
    other = api.submit(
        project, text="Create a box 10 x 10 x 10 mm", **{"Idempotency-Key": "k-2"}
    )
    assert other.status_code == 409 and other.json()["error"]["code"] == "CONFLICT"


def test_idempotency_keys_are_per_project_and_without_key_requests_differ(api: Api):
    a, b = api.project("A"), api.project("B")
    ra = api.submit(a, **{"Idempotency-Key": "same"}).json()["id"]
    rb = api.submit(b, **{"Idempotency-Key": "same"}).json()["id"]
    assert ra != rb
    r1, r2 = api.submit(a).json()["id"], api.submit(a).json()["id"]
    assert len({ra, r1, r2}) == 3


def test_job_creation_is_idempotent_and_the_key_is_checked(api: Api):
    project = api.project()
    body = {"text": FLAGSHIP}
    api.provider.queue(*flagship_script())
    first = api.client.post(
        f"{V1}/projects/{project}/jobs", json=body, headers={"Idempotency-Key": "j1"}
    )
    second = api.client.post(
        f"{V1}/projects/{project}/jobs", json=body, headers={"Idempotency-Key": "j1"}
    )
    assert (
        first.status_code == 202
        and second.status_code == 200
        and first.json()["id"] == second.json()["id"]
    )
    assert len(api.client.get(f"{V1}/projects/{project}/jobs").json()["items"]) == 1
    bad = api.client.post(
        f"{V1}/projects/{project}/jobs",
        json=body,
        headers={"Idempotency-Key": "no spaces allowed"},
    )
    assert (
        bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_PARAMETERS"
    )


def test_legacy_routes_keep_their_shape_and_error_bodies(api: Api):
    # F14: only /health stays open; the other legacy routes work in local mode only (tests/api/test_auth.py)
    assert api.anonymous().get("/health").status_code == 200
    missing = api.client.get("/definitely-missing")
    assert missing.json() == {"detail": "Not Found"}
