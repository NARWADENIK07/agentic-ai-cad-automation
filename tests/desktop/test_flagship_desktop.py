"""The flagship plate flow in the desktop shell against real FreeCAD (marker ``freecad``, F20).

The real built web app runs inside the Qt window, served by the gateway, which forwards to the real API
(real auth, jobs and WebSocket events, FreeCAD adapter, scripted model). The page is driven by the DOM.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

pytest.importorskip(
    "PySide6.QtWebEngineWidgets", reason="PySide6 with QtWebEngine is not installed"
)
from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from sqlalchemy import select  # noqa: E402

from api_support import ANSWERS, FLAGSHIP, Api, flagship_script  # noqa: E402
from apps.desktop.gateway import GatewayServer  # noqa: E402
from apps.desktop.main import DEFAULT_DIST  # noqa: E402
from apps.desktop.settings import DesktopSettings  # noqa: E402
from apps.desktop.window import MainWindow  # noqa: E402
from backend.app.core.environment_check import OUTPUT_DIR  # noqa: E402
from backend.app.database.models import CadRevision  # noqa: E402
from cad_adapters.freecad import FreeCADAdapter  # noqa: E402
from tests.desktop.support import serve  # noqa: E402

pytestmark = [
    pytest.mark.freecad,
    pytest.mark.skipif(
        not (DEFAULT_DIST / "index.html").is_file(), reason="apps/web is not built"
    ),
]

HELPERS = """
window.__t = {
  fill(label, value) {
    const text = [...document.querySelectorAll('label')].find(l => l.textContent.trim().startsWith(label));
    const el = text && (text.control || text.querySelector('input,textarea')) || document.querySelector(`[aria-label^="${label}"]`);
    if (!el) return false;
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  },
  click(pattern) {
    const re = new RegExp(pattern, 'i');
    const el = [...document.querySelectorAll('button')].find(b => !b.disabled && re.test((b.getAttribute('aria-label') || b.textContent).trim()));
    if (!el) return false;
    el.click();
    return true;
  },
  enter(label) {
    const el = document.querySelector(`[aria-label^="${label}"]`);
    if (!el) return false;
    el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    return true;
  },
  errors: [],
  has(text) { return document.body.innerText.includes(text); },
};
window.addEventListener('error', e => window.__t.errors.push(String(e.message)));
window.addEventListener('unhandledrejection', e => window.__t.errors.push(String(e.reason)));
1
"""


def pump(app: QApplication, condition: Callable[[], bool], seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.03)
    return False


def js(app: QApplication, window: MainWindow, code: str, seconds: float = 10.0):  # noqa: ANN201
    box: list = []
    window.page.runJavaScript(code, 0, box.append)
    assert pump(app, lambda: bool(box), seconds), code
    return box[0]


def until_js(
    app: QApplication, window: MainWindow, expression: str, seconds: float = 60.0
) -> None:
    if not pump(app, lambda: js(app, window, f"!!({expression})") is True, seconds):
        page_text = js(
            app,
            window,
            "document.body.innerText.slice(0, 1500) + ' | errors: ' + JSON.stringify(window.__t.errors) + ' | webgl: ' + !!document.createElement('canvas').getContext('webgl')",
        )  # what the user would see, for the failure message
        raise AssertionError(
            f"timed out waiting for: {expression}\n--- page ---\n{page_text}"
        )


def test_flagship_plate_flow_in_the_desktop_shell_on_freecad() -> None:
    app = QApplication.instance() or QApplication(["cadstudio-test"])
    root = (
        OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    )  # the Snap FreeCAD cannot read /tmp
    root.mkdir(parents=True)
    api = Api(root, adapter=FreeCADAdapter(), default_adapter="freecad")
    api.provider.queue(*flagship_script())
    window = gateway = None
    try:
        with serve(api.app) as upstream:
            gateway = GatewayServer(DEFAULT_DIST, upstream, 0)
            info = gateway.start()
            window = MainWindow(
                DesktopSettings(server_url=upstream), info.origin, root / "home"
            )
            window.show()
            window.view.load(QUrl(info.origin + "/register"))
            assert pump(app, lambda: window.page.url().path() == "/register", 20)
            until_js(app, window, "document.querySelector('input')")
            js(app, window, HELPERS)
            for label, value in (
                ("Name", "Ada"),
                ("Email", f"ada{uuid.uuid4().hex[:8]}@example.com"),
                ("Password", "correct horse battery"),
            ):
                assert (
                    js(
                        app,
                        window,
                        f"window.__t.fill({json.dumps(label)}, {json.dumps(value)})",
                    )
                    is True
                ), label
            assert (
                js(app, window, "window.__t.click('create account|register|sign up')")
                is True
            )
            until_js(app, window, "window.__t.has('What are we designing today?')", 30)

            assert (
                js(
                    app,
                    window,
                    f"window.__t.fill('Describe a part or a change', {json.dumps(FLAGSHIP)})",
                )
                is True
            )
            assert (
                js(app, window, "window.__t.enter('Describe a part or a change')")
                is True
            )
            until_js(
                app,
                window,
                "document.querySelector('[role=group][aria-label=Question]')",
                60,
            )
            assert js(app, window, "window.__t.click('^Plate corner')") is True
            assert (
                js(
                    app,
                    window,
                    f"window.__t.fill('How far from the plate edges', {json.dumps(ANSWERS['hole_edge_offset'])})",
                )
                is True
            )
            assert js(app, window, "window.__t.click('^Answer$')") is True
            until_js(
                app,
                window,
                "document.querySelector('[role=region][aria-label=Plan]')",
                60,
            )
            assert js(app, window, "window.__t.click('Approve and run')") is True
            until_js(app, window, "window.__t.has('Completed and validated.')", 180)
            assert js(app, window, "window.__t.has('Completed and validated.')") is True

            with api.runtime.session_factory() as session:
                revisions = list(session.scalars(select(CadRevision)))
            assert len(revisions) == 1 and revisions[0].validation_status in (
                "pass",
                "warn",
            )
    finally:
        if window is not None:
            window.close()
        if gateway is not None:
            gateway.stop()
        api.runtime.close()
        shutil.rmtree(root, ignore_errors=True)
