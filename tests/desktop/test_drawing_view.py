"""An uploaded PDF is read, shown and marked inside the Qt shell (F34), through the gateway, on the real API.

The engine of the shell is older than a current browser: the modern build of pdf.js calls JavaScript functions that it does
not have, so the web app ships the ``legacy`` build. This test fails when the sheet stays empty in the shell.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")

pytest.importorskip(
    "PySide6.QtWebEngineWidgets", reason="PySide6 with QtWebEngine is not installed"
)
from PySide6.QtCore import QPoint, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit  # noqa: E402

from apps.desktop.gateway import GatewayServer  # noqa: E402
from apps.desktop.main import DEFAULT_DIST  # noqa: E402
from apps.desktop.settings import DesktopSettings  # noqa: E402
from apps.desktop.window import MainWindow  # noqa: E402
from backend.app.api import create_app  # noqa: E402
from tests.desktop.support import serve  # noqa: E402
from tests.desktop.test_flagship_desktop import HELPERS, js, pump, until_js  # noqa: E402
from tests.e2e.web_backend import build_runtime  # noqa: E402

pytestmark = pytest.mark.skipif(
    not (DEFAULT_DIST / "index.html").is_file(), reason="apps/web is not built"
)
PLATE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "drawing_intake"
    / "flagship_plate.pdf"
)
ATTACH = """(() => {
  const input = document.querySelector('[data-testid=drawing-file]');
  const files = new DataTransfer();
  files.items.add(new File([Uint8Array.from(atob('%s'), c => c.charCodeAt(0))], 'plate.pdf', { type: 'application/pdf' }));
  input.files = files.files;
  input.dispatchEvent(new Event('change', { bubbles: true }));
  return true;
})()"""
DARK_PIXELS = """(() => {
  const c = document.querySelector('canvas.sheet__image');
  const p = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  let n = 0;
  for (let i = 0; i < p.length; i += 4) if (p[i] < 100 && p[i + 3] > 200) n++;
  return n;
})()"""


def choose_in_the_dialog(app: QApplication, window: MainWindow, file: Path) -> None:
    """The way of a person: Attach, the menu item, then the file dialog that the shell opens."""
    until_js(app, window, "window.__t.click('^attach$')", 10)
    where = "[...document.querySelectorAll('[role=menuitem]')].find(e => e.textContent.startsWith('Drawing (PDF'))"
    until_js(app, window, where, 10)
    box = json.loads(js(app, window, f"(() => {{ const b = {where}.getBoundingClientRect(); return JSON.stringify([b.x + b.width / 2, b.y + b.height / 2]); }})()"))  # fmt: skip
    seen: list[str] = []

    def answer() -> None:
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, QFileDialog):
            return
        timer.stop()
        assert dialog.fileMode() == QFileDialog.FileMode.ExistingFile
        name = dialog.findChild(QLineEdit, "fileNameEdit")
        assert name is not None
        name.setText(str(file))  # typed into "File name", then Open
        dialog.accept()
        seen.append(",".join(dialog.selectedFiles()))

    timer = QTimer()  # the dialog has an event loop of its own
    timer.timeout.connect(answer)
    timer.start(100)
    # A page may open a file dialog only after a real click, so this one goes through Qt.
    QTest.mouseClick(
        window.view.focusProxy(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(round(box[0]), round(box[1])),
    )
    opened = pump(app, lambda: bool(seen), 15)
    timer.stop()
    assert opened, "the shell opened no file dialog"
    assert seen == [str(file)]


@pytest.mark.parametrize("way", ["dialog", "page"])
def test_an_uploaded_pdf_is_shown_with_its_marks_in_the_shell(
    way: str, tmp_path: Path
) -> None:
    app = QApplication.instance() or QApplication(["cadstudio-test"])
    window = gateway = None
    try:
        with serve(create_app(build_runtime(tmp_path / "server"))) as upstream:
            gateway = GatewayServer(DEFAULT_DIST, upstream, 0)
            info = gateway.start()
            window = MainWindow(
                DesktopSettings(server_url=upstream), info.origin, tmp_path / "home"
            )
            window.show()
            window.view.load(QUrl(info.origin + "/register"))
            assert pump(app, lambda: window.page.url().path() == "/register", 20)
            until_js(app, window, "document.querySelector('form')", 20)
            js(app, window, HELPERS)
            for label, value in (
                ("Name", "Ada"),
                ("Email", "shell@example.com"),
                ("Password", "correct horse battery"),
            ):
                until_js(app, window, f"window.__t.fill('{label}', '{value}')", 10)
            until_js(app, window, "window.__t.click('create account|register')", 10)
            until_js(app, window, "document.querySelector('[data-testid=drawing-file]')", 20)  # fmt: skip
            if way == "dialog":
                choose_in_the_dialog(app, window, PLATE)
            else:
                js(app, window, ATTACH % base64.b64encode(PLATE.read_bytes()).decode())
            until_js(app, window, "document.querySelector('[data-testid=attached][data-state=ready]')", 30)  # fmt: skip
            until_js(app, window, "window.__t.click('^send$')", 10)
            until_js(app, window, "document.querySelector('.mark')", 20)
            assert js(app, window, DARK_PIXELS) > 500  # the lines of the plate
            assert js(app, window, "document.querySelectorAll('.mark').length") == 15
            assert js(app, window, "window.__t.errors.length") == 0
    finally:
        if window is not None:
            window.close()
        if gateway is not None:
            gateway.stop()
