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

from PySide6.QtWidgets import QApplication  # noqa: E402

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
    app, window, _ = shell
    assert wait_for(app, lambda: "No CAD connected" in window.strip.text())
    assert window.strip.isVisibleTo(window)
    assert "Model:" in window.strip.text()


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
        assert "did not answer" in window.error_text.text()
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


def test_strip_text_states() -> None:
    assert "via bridge Office PC" in strip_text(
        BridgeStatus(
            state="online",
            adapter_id="freecad",
            cad_version="1.1.4",
            device="Office PC",
        ),
        "Model: local",
    )
    assert strip_text(BridgeStatus(state="offline"), None).startswith(
        "No CAD connected (bridge offline)"
    )
    assert "connecting" in strip_text(BridgeStatus(state="connecting"), None)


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
