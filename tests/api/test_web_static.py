"""The API can serve the built web app (F31). Off by default; never shadows an API route."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.api.app import create_app
from backend.app.api.static_web import WEB_DIST_ENV, WebDistError


def _unused_runtime():
    raise AssertionError("serving static files must not build the runtime")


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<html>CAD Studio</html>", encoding="utf-8")
    (root / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
    return root


@pytest.fixture
def client(dist: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv(WEB_DIST_ENV, str(dist))
    return TestClient(create_app(_unused_runtime))


def test_the_app_shell_and_deep_links_are_served(client: TestClient) -> None:
    for path in ("/", "/projects/proj_1/documents", "/settings"):
        reply = client.get(path)
        assert reply.status_code == 200 and "CAD Studio" in reply.text, path
        assert reply.headers["cache-control"] == "no-cache"
        assert reply.headers["x-content-type-options"] == "nosniff"


def test_assets_are_cached_and_a_missing_asset_is_a_404(client: TestClient) -> None:
    ok = client.get("/assets/app.js")
    assert ok.status_code == 200 and "immutable" in ok.headers["cache-control"]
    missing = client.get("/assets/nope.js")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize(
    "path",
    [
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/assets/../../secret.txt",
        "/..%2fsecret.txt",
        "//etc/passwd",
    ],
)
def test_nothing_outside_the_folder_is_read(client: TestClient, path: str) -> None:
    reply = client.get(path)
    assert "outside" not in reply.text
    assert "root:" not in reply.text


def test_api_paths_are_never_answered_with_the_app_shell(client: TestClient) -> None:
    reply = client.get("/api/v1/does-not-exist")
    assert reply.status_code == 404
    assert reply.json()["error"]["code"] == "NOT_FOUND"
    assert "CAD Studio" not in reply.text
    assert client.get("/api").status_code == 404


def test_existing_api_routes_are_not_shadowed(client: TestClient) -> None:
    # /api/v1/health is a real route; with no runtime it must be answered by its handler, not by the static route.
    reply = client.get("/api/v1/health")
    assert reply.status_code == 200 and reply.json()["status"] == "ok"
    assert "CAD Studio" not in reply.text
    legacy = client.get("/health")
    assert legacy.status_code == 200 and "CAD Studio" not in legacy.text


def test_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(WEB_DIST_ENV, raising=False)
    client = TestClient(create_app(_unused_runtime))
    assert client.get("/").status_code == 404
    assert client.get("/settings").status_code == 404


def test_a_missing_dist_is_a_clear_startup_error_without_a_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = tmp_path / "empty-folder-name"
    empty.mkdir()
    monkeypatch.setenv(WEB_DIST_ENV, str(empty))
    with pytest.raises(WebDistError) as raised:
        create_app(_unused_runtime)
    assert "index.html" in str(raised.value) and "empty-folder-name" not in str(
        raised.value
    )
