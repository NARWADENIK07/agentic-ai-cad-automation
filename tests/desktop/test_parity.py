"""Screenshot parity (F20): the web UI inside the Qt shell looks like the same UI in Chromium.

References are made by ``apps/web/e2e/desktop-parity.spec.ts`` (Playwright Chromium, 1280x800). The shell draws the
same built app; fonts are bundled, so only anti-aliasing may differ. Tolerance: 3 % of pixels, 24 levels per channel.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")

pytest.importorskip(
    "PySide6.QtWebEngineWidgets", reason="PySide6 with QtWebEngine is not installed"
)
from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from apps.desktop.gateway import GatewayServer  # noqa: E402
from apps.desktop.main import DEFAULT_DIST  # noqa: E402
from apps.desktop.settings import DesktopSettings  # noqa: E402
from apps.desktop.window import MainWindow  # noqa: E402
from tests.desktop.support import serve, upstream_app  # noqa: E402
from tests.desktop.test_shell_smoke import evaluate, wait_for  # noqa: E402

REFERENCES = (
    Path(__file__).resolve().parents[2] / "apps" / "web" / "e2e" / "__desktop_parity__"
)
MAX_DIFFERENT_PIXELS = 0.03
CHANNEL_TOLERANCE = 24

pytestmark = pytest.mark.skipif(
    not (DEFAULT_DIST / "index.html").is_file(), reason="apps/web is not built"
)


def different_ratio(a: QImage, b: QImage) -> float:
    a, b = (
        a.convertToFormat(QImage.Format.Format_RGB32),
        b.convertToFormat(QImage.Format.Format_RGB32),
    )
    assert a.size() == b.size(), f"sizes differ: {a.size()} vs {b.size()}"
    width, height = a.width(), a.height()
    raw_a, raw_b = bytes(a.constBits()), bytes(b.constBits())
    stride_a, stride_b = a.bytesPerLine(), b.bytesPerLine()
    different = 0
    for y in range(height):
        row_a, row_b = (
            raw_a[y * stride_a : y * stride_a + width * 4],
            raw_b[y * stride_b : y * stride_b + width * 4],
        )
        if row_a == row_b:
            continue
        for x in range(0, width * 4, 4):
            if any(
                abs(row_a[x + c] - row_b[x + c]) > CHANNEL_TOLERANCE for c in range(3)
            ):
                different += 1
    return different / (width * height)


def distinct_colors(image: QImage) -> int:
    converted = image.convertToFormat(
        QImage.Format.Format_RGB32
    )  # keep it alive while its buffer is read
    raw = bytes(converted.constBits())
    return len({raw[i : i + 4] for i in range(0, len(raw), 4 * 101)})


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("path", ["login", "register"])
def test_shell_matches_chromium(path: str, theme: str, tmp_path: Path) -> None:
    reference = QImage(str(REFERENCES / f"{path}-{theme}-1280x800.png"))
    assert not reference.isNull(), (
        "reference image missing: with the owner's yes, run "
        "`CADSTUDIO_UPDATE_PARITY=1 npx playwright test desktop-parity` in apps/web; "
        "without the variable the test writes no reference"
    )
    app = QApplication.instance() or QApplication(["cadstudio-test"])
    with serve(upstream_app()) as upstream:
        gateway = GatewayServer(DEFAULT_DIST, upstream, 0)
        info = gateway.start()
        window = MainWindow(
            DesktopSettings(server_url=upstream), info.origin, tmp_path / "home"
        )
        window.resize(1500, 1100)
        window.view.setFixedSize(1280, 800)
        window.show()
        try:
            assert wait_for(
                app, lambda: window.page.url().toString().startswith(info.origin)
            )
            evaluate(
                app, window, f"localStorage.setItem('cadstudio.theme', '{theme}'); 1"
            )
            window.view.load(QUrl(f"{info.origin}/{path}"))
            assert wait_for(app, lambda: window.page.url().path() == f"/{path}")
            assert wait_for(
                app,
                lambda: (
                    evaluate(app, window, "!!document.querySelector('form')") is True
                ),
            )
            assert wait_for(
                app,
                lambda: (
                    evaluate(app, window, "document.documentElement.dataset.theme")
                    == theme
                ),
            )
            evaluate(
                app,
                window,
                "document.fonts.ready.then(() => { window.__fonts = true; }); 1",
            )
            assert wait_for(
                app, lambda: evaluate(app, window, "window.__fonts === true") is True
            )
            wait_for(app, lambda: False, 0.5)  # let the last frame paint
            shot = window.view.grab().toImage()
            shot.save(str(tmp_path / f"{path}-{theme}.png"))
            assert distinct_colors(shot) > 4, (
                "the grab is blank: the web view was not painted (a blank page must not pass parity)"
            )
            assert window.stack.currentWidget() is window.view, (
                "the error panel hid the web view"
            )
            ratio = different_ratio(shot, reference)
            assert ratio <= MAX_DIFFERENT_PIXELS, (
                f"{ratio:.1%} of pixels differ (saved {tmp_path / f'{path}-{theme}.png'})"
            )
        finally:
            window.close()
            gateway.stop()
