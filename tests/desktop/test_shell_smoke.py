"""Offscreen smoke tests of the Qt shell (F20). Skipped when QtWebEngine cannot start on this machine."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")

pytest.importorskip(
    "PySide6.QtWebEngineWidgets", reason="PySide6 with QtWebEngine is not installed"
)

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402
from starlette.applications import Starlette  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402

from apps.desktop.gateway import GatewayServer  # noqa: E402
from apps.desktop.settings import DesktopSettings  # noqa: E402
from apps.desktop.window import MainWindow, strip_text  # noqa: E402
from apps.desktop.channel import BridgeStatus  # noqa: E402
from tests.desktop.support import make_dist, serve, upstream_app  # noqa: E402


@pytest.fixture(scope="module")
def qapp() -> Iterator[QApplication]:
    app = QApplication.instance() or QApplication(["cadstudio-test"])
    yield app


def wait_for(
    app: QApplication, condition: Callable[[], bool], seconds: float = 20.0
) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


def evaluate(app: QApplication, window: MainWindow, js: str, seconds: float = 10.0):  # noqa: ANN201
    box: list = []
    window.page.runJavaScript(js, 0, box.append)
    assert wait_for(app, lambda: bool(box), seconds), f"no answer for {js}"
    return box[0]


@pytest.fixture()
def shell(qapp: QApplication, tmp_path: Path):  # noqa: ANN201
    dist = make_dist(tmp_path / "dist")
    (dist / "index.html").write_text(
        "<!doctype html><title>CAD Studio</title><body><div id=root>ready</div></body>",
        encoding="utf-8",
    )
    with serve(upstream_app()) as upstream:
        gateway = GatewayServer(dist, upstream, 0)
        info = gateway.start()
        settings = DesktopSettings(server_url=upstream)
        window = MainWindow(
            settings, info.origin, tmp_path / "home", notice=info.notice
        )
        window.show()
        try:
            yield qapp, window, info
        finally:
            window.close()
            gateway.stop()


def test_window_opens_and_ui_loads(shell) -> None:  # noqa: ANN001
    app, window, info = shell
    assert wait_for(app, lambda: window.page.url().toString().startswith(info.origin))
    assert wait_for(
        app,
        lambda: (
            evaluate(
                app,
                window,
                "document.getElementById('root') && document.getElementById('root').textContent",
            )
            == "ready"
        ),
    )
    assert evaluate(app, window, "document.title") == "CAD Studio"
    assert window.windowTitle() == "CAD Studio"


def test_bridge_status_strip_is_visible(shell) -> None:  # noqa: ANN001
    """No bridge is set up here. That says nothing about the CAD system of the server, so the strip must not deny it."""
    app, window, _ = shell
    assert wait_for(app, lambda: window.model_text is None and window.server_ok)
    assert "No CAD connected" not in window.strip.text()
    assert "No CAD bridge is set up on this computer" in window.strip.text()
    assert window.strip.isVisibleTo(window)
    assert "Model:" in window.strip.text()


def with_model(is_local: bool) -> Starlette:
    """The stub server with the answer of ``GET /diagnostics`` in local mode, where no sign-in is needed."""

    async def diagnostics(_request: Request) -> JSONResponse:
        return JSONResponse(
            {"status": "ok", "model": {"id": "m", "is_local": is_local}}
        )

    app = upstream_app()
    app.router.routes.append(Route("/api/v1/diagnostics", diagnostics))
    return app


@pytest.mark.parametrize(
    ("is_local", "expected"),
    [
        (
            True,
            "Server default model: request text goes to a model program on the server's computer",
        ),
        (False, "Server default model: request text goes to a cloud model provider"),
    ],
)
def test_the_strip_says_where_the_default_model_runs(
    qapp: QApplication, tmp_path: Path, is_local: bool, expected: str
) -> None:
    """Evidence: ``is_local`` is an address on the computer of the server (``is_loopback_url``,
    llm_gateway/providers/ollama.py). The server may be another computer, and a project may use another model."""
    with serve(with_model(is_local)) as upstream:
        gateway = GatewayServer(make_dist(tmp_path / "dist"), upstream, 0)
        info = gateway.start()
        window = MainWindow(
            DesktopSettings(server_url=upstream), info.origin, tmp_path / "home"
        )
        window.show()
        try:
            assert wait_for(qapp, lambda: window.model_text is not None)
            assert expected in window.strip.text()
            assert "this computer)" not in window.strip.text()
        finally:
            window.close()
            gateway.stop()


def test_page_can_call_the_channel_and_unlisted_calls_fail(shell) -> None:  # noqa: ANN001
    app, window, info = shell
    assert wait_for(app, lambda: window.page.url().toString().startswith(info.origin))
    assert wait_for(
        app, lambda: evaluate(app, window, "typeof window.cadDesktop") == "object"
    )
    evaluate(
        app,
        window,
        "window.__answer = null; window.cadDesktop.bridgeStatus(v => { window.__answer = v; }); 1",
    )
    assert wait_for(app, lambda: evaluate(app, window, "window.__answer") is not None)
    state = evaluate(app, window, "window.__answer")
    assert json.loads(state)["data"]["state"] in (
        "unknown",
        "offline",
        "online",
        "connecting",
    )
    for forbidden in ("runCommand", "readFile", "openUrl", "quit", "settings", "exec"):
        assert (
            evaluate(app, window, f"typeof window.cadDesktop.{forbidden}")
            == "undefined"
        ), forbidden


def test_server_down_shows_the_error_panel(qapp: QApplication, tmp_path: Path) -> None:
    dist = make_dist(tmp_path / "dist")
    gateway = GatewayServer(dist, "http://127.0.0.1:9", 0)
    info = gateway.start()
    window = MainWindow(
        DesktopSettings(server_url="http://127.0.0.1:9"), info.origin, tmp_path / "home"
    )
    window.show()
    try:
        assert wait_for(qapp, lambda: window.stack.currentWidget() is window.panel)
        text = window.error_text.text()
        assert "did not answer" in text
        assert "http://127.0.0.1:9" in text
        assert window.error_title.text() == "Cannot reach the server"
        shown = (window.error_title, window.error_text)
        assert all(label.isVisibleTo(window) for label in shown)
        buttons = [
            b for b in window.panel.findChildren(QPushButton) if b.isVisibleTo(window)
        ]
        assert [b.text() for b in buttons] == ["Retry", "Change server"]
        assert "the address is right" in text
    finally:
        window.close()
        gateway.stop()


def test_port_notice_is_shown(qapp: QApplication, tmp_path: Path) -> None:
    gateway = GatewayServer(make_dist(tmp_path / "dist"), "http://127.0.0.1:9", 0)
    info = gateway.start()
    window = MainWindow(
        DesktopSettings(),
        info.origin,
        tmp_path / "home",
        notice="Port 1 is already in use ... sign in again",
    )
    window.show()
    try:
        assert (
            window.notice.isVisibleTo(window)
            and "sign in again" in window.notice.text()
        )
    finally:
        window.close()
        gateway.stop()


def test_strip_text_online() -> None:
    online = BridgeStatus(
        state="online", adapter_id="freecad", cad_version="1.1.4", device="Office PC"
    )
    assert "via bridge Office PC" in strip_text(online, "Model: local")
    assert "FreeCAD 1.1.4" in strip_text(online, "Model: local")


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("connecting", "CAD bridge on this computer: connecting"),
        ("offline", "CAD bridge on this computer: not running"),
        ("unknown", "CAD bridge on this computer: status not known"),
    ],
)
def test_strip_text_speaks_only_about_the_bridge(state: str, expected: str) -> None:
    text = strip_text(BridgeStatus(state=state), None)
    assert text.startswith(expected)
    assert "No CAD connected" not in text


def test_strip_text_keeps_an_unknown_cad_system() -> None:
    assert "later_cad" in strip_text(
        BridgeStatus(state="online", adapter_id="later_cad"), None
    )


def test_channel_object_declares_only_the_allowlisted_methods(shell) -> None:  # noqa: ANN001
    _, window, _ = shell
    meta = window.channel.metaObject()
    declared = {
        bytes(meta.method(i).name()).decode()
        for i in range(meta.methodOffset(), meta.methodCount())
    }
    assert declared == {
        "openFileDialog",
        "revealInFolder",
        "bridgeStatus",
        "bridgeStatusChanged",
    }
