"""Qt layer of the desktop shell (F20): window, web view, status strip, error panel, tray, channel object.

The web UI is the built ``apps/web`` app served by the loopback gateway. This module adds only the native
parts; every decision (navigation, channel calls, status mapping) lives in the pure modules beside it.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from PySide6.QtCore import QFile, QIODevice, QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QIcon,
    QKeySequence,
    QPainter,
    QPixmap,
)
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
    QMenu,
)

from apps.desktop.bridge_status import read_bridge_status
from apps.desktop.channel import BridgeStatus, ChannelPolicy
from apps.desktop.navigation import NavigationGuard
from apps.desktop.settings import DesktopSettings
from common.version import app_version

APP_NAME = "CAD Studio"
POLL_SECONDS = 3.0
STATE_COLORS = {
    "online": "#3f8f5a",
    "connecting": "#c58a2b",
    "offline": "#8a8a85",
    "unknown": "#8a8a85",
}
FILE_FILTERS = {
    "fcstd": "FreeCAD files (*.FCStd *.fcstd)",
    "step": "STEP files (*.step *.stp)",
    "any": "CAD files (*.FCStd *.fcstd *.step *.stp)",
}


class DesktopChannel(QObject):
    """The QWebChannel object ``desktop``. Exactly three slots; all of them call ``ChannelPolicy``.

    The origin is read from the page at call time, so a page that is not the gateway origin is refused even if
    it somehow reached the channel. Qt's own ``deleteLater`` is exposed by QWebChannel to every registered
    object; it can only remove this object (the page loses native calls), never reach other code.
    """

    bridgeStatusChanged = Signal(str)  # noqa: N815 - JS-facing name

    def __init__(
        self,
        policy: ChannelPolicy,
        current_origin: Callable[[], str],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._policy, self._origin = policy, current_origin
        self.setObjectName("desktop")

    def _run(self, name: str, args: dict[str, Any]) -> str:
        return json.dumps(self._policy.call(self._origin(), name, args))

    @Slot(str, result=str)
    def openFileDialog(self, kind: str) -> str:  # noqa: N802
        return self._run("openFileDialog", {"kind": kind})

    @Slot(str, result=str)
    def revealInFolder(self, artifact_path: str) -> str:  # noqa: N802
        return self._run("revealInFolder", {"artifact_path": artifact_path})

    @Slot(result=str)
    def bridgeStatus(self) -> str:  # noqa: N802
        return self._run("bridgeStatus", {})


class GuardedPage(QWebEnginePage):
    """Loads only the gateway origin; other web links open in the system browser; new windows never open."""

    def __init__(
        self,
        profile: QWebEngineProfile,
        guard: NavigationGuard,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(profile, parent)
        self._guard = guard

    def acceptNavigationRequest(
        self, url: QUrl, nav_type: QWebEnginePage.NavigationType, is_main_frame: bool
    ) -> bool:  # noqa: N802
        decision = self._guard.decide(url.toString())
        if decision == "allow":
            return True
        if decision == "external" and is_main_frame:
            QDesktopServices.openUrl(url)
        return False

    def createWindow(
        self, _type: QWebEnginePage.WebWindowType
    ) -> QWebEnginePage | None:  # noqa: N802
        return None

    def javaScriptConsoleMessage(
        self, level: Any, message: str, line: int, source: str
    ) -> None:  # noqa: N802
        return  # page console output is never logged: it can hold tokens or document data


def origin_of(url: QUrl) -> str:
    """``scheme://host:port`` of a URL, the form ``ChannelPolicy`` compares."""
    return (
        f"{url.scheme()}://{url.host()}:{url.port()}"
        if url.port() > 0
        else f"{url.scheme()}://{url.host()}"
    )


def _dot(color: str) -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(4, 4, 24, 24)
    painter.end()
    return QIcon(pixmap)


CAD_NAMES = {"freecad": "FreeCAD", "mock": "Simulated CAD"}
BRIDGE_TEXT = {
    "connecting": "CAD bridge on this computer: connecting",
    "offline": "CAD bridge on this computer: not running",
    "unknown": "CAD bridge on this computer: status not known",
}
NO_BRIDGE = "No CAD bridge is set up on this computer"
# "On the server's computer": ``is_local`` is an address on the computer of the server (``is_loopback_url``,
# llm_gateway/providers/ollama.py), which can be another computer than this one. A project may use another model.
LOCAL_MODEL = "Server default model: request text goes to a model program on the server's computer"
CLOUD_MODEL = "Server default model: request text goes to a cloud model provider"


def bridge_text(bridge: BridgeStatus, *, set_up: bool = True) -> str:
    """The bridge on this computer, in words. It says nothing about the CAD system of the server."""
    if not set_up:
        return NO_BRIDGE
    if bridge.state != "online":
        return BRIDGE_TEXT[bridge.state]
    cad = CAD_NAMES.get(bridge.adapter_id or "", bridge.adapter_id or "connected")
    version = f" {bridge.cad_version}" if bridge.cad_version else ""
    device = f" {bridge.device}" if bridge.device else ""
    return f"CAD: {cad}{version} via bridge{device}"


def strip_text(
    bridge: BridgeStatus, model: str | None, *, bridge_set_up: bool = True
) -> str:
    """The native status line. Pure text; tested without a display."""
    first = bridge_text(bridge, set_up=bridge_set_up)
    return f"{first}   ·   {model or 'Model: shown in the chat after sign-in'}"


class Poller(QObject):
    """Reads the bridge status port, the server health and the model kind every few seconds, off the UI thread."""

    updated = Signal(
        object, bool, object
    )  # BridgeStatus, server_ok, model text or None

    def __init__(
        self,
        settings: DesktopSettings,
        gateway_origin: str,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings, self._origin = settings, gateway_origin
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(
            target=self._loop, name="cadstudio-poller", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def refresh(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            token = (
                self._settings.bridge_status_token.get_secret_value()
                if self._settings.bridge_status_token
                else None
            )
            bridge = read_bridge_status(self._settings.bridge_status_url, token)
            server_ok, model = self._probe_server()
            self.updated.emit(bridge, server_ok, model)
            self._wake.wait(POLL_SECONDS)
            self._wake.clear()

    def _probe_server(self) -> tuple[bool, str | None]:
        try:
            health = httpx.get(self._origin + "/api/v1/health", timeout=3)
            if health.status_code != 200:
                return False, None
            diag = httpx.get(self._origin + "/api/v1/diagnostics", timeout=3)
            if diag.status_code == 200:
                model = (diag.json() or {}).get("model") or {}
                if model:
                    return True, LOCAL_MODEL if model.get("is_local") else CLOUD_MODEL
            return True, None
        except (httpx.HTTPError, ValueError):
            return False, None


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings: DesktopSettings,
        origin: str,
        home: Path,
        *,
        notice: str | None = None,
        on_server_change: Callable[[str], str] | None = None,
        devtools: bool = False,
    ) -> None:
        super().__init__()
        self.settings, self.origin, self.home = settings, origin, home
        self._on_server_change = on_server_change
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 800)

        self.profile = QWebEngineProfile("cadstudio", self)
        self.profile.setPersistentStoragePath(str(home / "webdata"))
        self.profile.setCachePath(str(home / "webcache"))
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        )
        self.page = GuardedPage(self.profile, NavigationGuard(origin), self)
        web_settings = self.page.settings()
        web_settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False
        )
        web_settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False
        )
        web_settings.setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False
        )
        web_settings.setAttribute(
            QWebEngineSettings.WebAttribute.AllowRunningInsecureContent, False
        )

        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        if not devtools:
            self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self.policy = ChannelPolicy(
            origin,
            reveal_roots=settings.reveal_roots(),
            pick_file=self._pick_file,
            reveal=lambda p: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(p if p.is_dir() else p.parent))
            ),
            bridge_status=lambda: self.bridge,
        )
        self.channel = DesktopChannel(
            self.policy, lambda: origin_of(self.page.url()), self
        )
        self.web_channel = QWebChannel(self)
        self.web_channel.registerObject("desktop", self.channel)
        self.page.setWebChannel(self.web_channel)
        self._install_bootstrap()

        self.bridge = BridgeStatus(state="unknown")
        self.model_text: str | None = None
        self.server_ok = True

        self.notice = QLabel(notice or "")
        self.notice.setWordWrap(True)
        self.notice.setObjectName("portNotice")
        self.notice.setVisible(bool(notice))
        self.notice.setStyleSheet("background:#f3e6c8;color:#3d3a2e;padding:6px 12px;")

        self.panel = self._error_panel()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.view)
        self.stack.addWidget(self.panel)
        center = QWidget()
        layout = QVBoxLayout(center)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.notice)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(center)

        self.strip = QLabel()
        self.strip.setObjectName("statusStrip")
        self.strip.setContentsMargins(12, 2, 12, 2)
        self.statusBar().addWidget(self.strip, 1)
        self.statusBar().setSizeGripEnabled(False)

        self._build_menu()
        self.tray = self._build_tray()
        self._render_status()

        self.poller = Poller(settings, origin, self)
        self.poller.updated.connect(self._on_poll)
        self.view.load(QUrl(origin + "/"))
        self.poller.start()

    # -- pieces ---------------------------------------------------------------------------------------------
    def _install_bootstrap(self) -> None:
        source = QFile(":/qtwebchannel/qwebchannel.js")
        if not source.open(QIODevice.OpenModeFlag.ReadOnly):
            return
        lib = bytes(source.readAll()).decode("utf-8")
        source.close()
        script = QWebEngineScript()
        script.setName("cadstudio-desktop-channel")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(
            lib
            + "\nnew QWebChannel(qt.webChannelTransport, function (c) { window.cadDesktop = c.objects.desktop; "
            "window.dispatchEvent(new Event('desktop:ready')); });"
        )
        self.page.scripts().insert(script)

    def _error_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("errorPanel")
        box = QVBoxLayout(panel)
        box.addStretch(1)
        self.error_title = QLabel("Cannot reach the server")
        self.error_title.setStyleSheet("font-size:20px;")
        self.error_text = QLabel()
        self.error_text.setWordWrap(True)
        retry = QPushButton("Retry")
        retry.clicked.connect(self.retry)
        change = QPushButton("Change server")
        change.clicked.connect(self.change_server)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(retry)
        row.addWidget(change)
        row.addStretch(1)
        for widget in (self.error_title, self.error_text):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(widget)
        box.addLayout(row)
        box.addStretch(2)
        return panel

    def _build_menu(self) -> None:
        bar = self.menuBar()
        file_menu = bar.addMenu("&File")
        open_action = QAction("Open CAD file…", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self.open_cad_file)
        quit_action = QAction("Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.quit_app)
        file_menu.addActions([open_action, quit_action])
        view_menu = bar.addMenu("&View")
        for text, shortcut, slot in (
            ("Reload", QKeySequence.StandardKey.Refresh, self.view.reload),
            ("Zoom in", QKeySequence.StandardKey.ZoomIn, lambda: self._zoom(0.1)),
            ("Zoom out", QKeySequence.StandardKey.ZoomOut, lambda: self._zoom(-0.1)),
            ("Actual size", None, lambda: self.view.setZoomFactor(1.0)),
        ):
            action = QAction(text, self)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(slot)
            view_menu.addAction(action)
        help_menu = bar.addMenu("&Help")
        about = QAction("About", self)
        about.triggered.connect(
            lambda: QMessageBox.about(
                self,
                APP_NAME,
                f"{APP_NAME} {app_version()} desktop shell\nServer: {self.settings.server_url}\nThe interface is the same as the web app.",
            )
        )
        logs = QAction("Open logs folder", self)
        logs.triggered.connect(self.open_logs)
        help_menu.addActions([about, logs])

    def _build_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(_dot(STATE_COLORS["unknown"]), self)
        menu = QMenu()
        self.tray_status = QAction(BRIDGE_TEXT["unknown"], menu)
        self.tray_status.setEnabled(False)
        show = QAction("Show window", menu)
        show.triggered.connect(self.bring_to_front)
        quit_action = QAction("Quit", menu)
        quit_action.triggered.connect(self.quit_app)
        menu.addActions([self.tray_status, show, quit_action])
        tray.setContextMenu(menu)
        tray.setToolTip(APP_NAME)
        tray.activated.connect(
            lambda reason: (
                self.bring_to_front()
                if reason == QSystemTrayIcon.ActivationReason.Trigger
                else None
            )
        )
        tray._menu = menu  # keep alive
        tray.show()
        return tray

    # -- behaviour ------------------------------------------------------------------------------------------
    def _zoom(self, delta: float) -> None:
        self.view.setZoomFactor(max(0.5, min(3.0, self.view.zoomFactor() + delta)))

    def _pick_file(self, kind: str) -> Path | None:
        name, _ = QFileDialog.getOpenFileName(
            self,
            "Open CAD file",
            str(Path.home()),
            FILE_FILTERS.get(kind, FILE_FILTERS["any"]),
        )
        return Path(name) if name else None

    def open_cad_file(self) -> None:
        """Menu: pick a file natively and hand it to the page as a ``desktop:file-chosen`` event."""
        result = self.policy.call(self.origin, "openFileDialog", {"kind": "fcstd"})
        if not result["ok"]:
            QMessageBox.warning(self, APP_NAME, result["error"]["message"])
            return
        if result["data"] is None:
            return
        detail = json.dumps(result["data"])
        js = f"window.dispatchEvent(new CustomEvent('desktop:file-chosen', {{detail: {detail}, cancelable: true}}))"
        self.page.runJavaScript(js, 0, self._after_dispatch)

    def _after_dispatch(self, not_handled: Any) -> None:
        if (
            not_handled
        ):  # nobody called preventDefault: the current screen cannot take a file
            QMessageBox.information(
                self,
                APP_NAME,
                "Open a project page first, then choose File > Open CAD file.",
            )

    def open_logs(self) -> None:
        folder = self.home / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def retry(self) -> None:
        self.poller.refresh()
        self.view.reload()

    def change_server(self) -> None:
        if self._on_server_change is None:
            return
        url, ok = QInputDialog.getText(
            self,
            "Change server",
            "Server address (http:// or https://):",
            text=self.settings.server_url,
        )
        if ok and url.strip():
            problem = self._on_server_change(url.strip())
            if problem:
                QMessageBox.warning(self, APP_NAME, problem)
            else:
                self.view.reload()

    def _on_poll(
        self, bridge: BridgeStatus, server_ok: bool, model: str | None
    ) -> None:
        self.bridge, self.model_text, self.server_ok = bridge, model, server_ok
        self._render_status()
        if not server_ok:
            self.error_text.setText(
                f"The server at {self.settings.server_url} did not answer. "
                "Check that it is running and that the address is right, then retry."
            )
        self.stack.setCurrentWidget(self.view if server_ok else self.panel)

    def _render_status(self) -> None:
        set_up = self.settings.bridge_status_url is not None
        self.strip.setText(
            strip_text(self.bridge, self.model_text, bridge_set_up=set_up)
        )
        self.strip.setProperty("bridgeState", self.bridge.state)
        if self.tray is not None:
            self.tray.setIcon(_dot(STATE_COLORS[self.bridge.state]))
            self.tray_status.setText(bridge_text(self.bridge, set_up=set_up))
            self.tray.setToolTip(
                f"{APP_NAME} · {bridge_text(self.bridge, set_up=set_up)}"
            )
        self.channel.bridgeStatusChanged.emit(
            json.dumps(self.bridge.model_dump(mode="json"))
        )

    def bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self) -> None:
        self.close()
        QApplication.quit()

    def closeEvent(self, event: Any) -> None:  # noqa: N802
        self.poller.stop()
        if self.tray is not None:
            self.tray.hide()
        super().closeEvent(event)
