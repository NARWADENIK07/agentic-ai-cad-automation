"""Starts the live view with FreeCAD's window: loads the handlers, listens, writes the session file (F57)."""

import hashlib
import importlib.util
import json
import os
import secrets

import FreeCAD as App
from PySide6 import QtCore

RUNTIME_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "freecad_runtime.py")  # fmt: skip
HOME_ENV = "CADSTUDIO_LIVE_HOME"  # another folder than the default; the server must name the same one
_live = {}  # keeps the objects alive; Qt drops what Python forgets


def live_home():
    """``~/CADStudioLive`` in the person's real home. Snap changes HOME and says so in SNAP_REAL_HOME."""
    home = os.environ.get("SNAP_REAL_HOME") or os.path.expanduser("~")
    return os.environ.get(HOME_ENV) or os.path.join(home, "CADStudioLive")


def load_runtime():
    """The handlers and the digest of their files, read before the import.

    The same rule as ``runtime_digest`` in the app's ``cad_engine/executor/runtime_files.py``.
    Only this copy is loaded: the two variables belong to FreeCAD processes that the app starts (C13), so a value that
    this window inherited is dropped.
    """
    for name in ("CADSTUDIO_RUNTIME_PATH", "CADSTUDIO_REQUEST_FILE"):
        os.environ.pop(name, None)
    package = os.path.join(os.path.dirname(RUNTIME_FILE), "cad_runtime")
    names = sorted(n for n in os.listdir(package) if n.endswith(".py"))
    digest = hashlib.sha256()
    for path in [RUNTIME_FILE] + [os.path.join(package, n) for n in names]:
        with open(path, "rb") as handle:
            content = hashlib.sha256(handle.read()).digest()
        digest.update(os.path.basename(path).encode("utf-8") + b"\0" + content)
    spec = importlib.util.spec_from_file_location("cadstudio_runtime", RUNTIME_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, digest.hexdigest()


def write_session(path, port, token):
    """Replace the session file by a new one that only this user can read."""
    new = path + ".new"
    if os.path.lexists(new):
        os.remove(new)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:  # fmt: skip
        json.dump({"v": 1, "port": port, "token": token}, handle)
    os.replace(new, path)


def remove_session(path, token):
    """Remove the session file at exit, unless a FreeCAD that started later has replaced it."""
    try:
        with open(path, encoding="utf-8") as handle:
            mine = json.load(handle).get("token") == token
        if mine:
            os.remove(path)
    except (OSError, ValueError):
        pass


def schedule():
    """Called by InitGui.py. The window is not complete yet, so wait for the event loop."""
    QtCore.QTimer.singleShot(1000, start)


def start():
    from .panel import Panel, pause_ms

    panel = Panel()
    _live["panel"] = panel
    try:
        from .drawer import FreeCADDrawer
        from .server import LiveServer
        from .session import LiveSession

        home = live_home()
        documents = os.path.join(home, "documents")
        os.makedirs(home, mode=0o700, exist_ok=True)
        os.makedirs(documents, mode=0o700, exist_ok=True)
        runtime, digest = load_runtime()
        token = secrets.token_urlsafe(32)
        session = LiveSession(
            FreeCADDrawer(runtime),
            documents,
            digest,
            token,
            QtCore.QTimer.singleShot,
            pause_ms,
            panel.notify,
        )
        server = LiveServer(session)
        path = os.path.join(home, "session.json")
        write_session(path, server.listen(), token)
        _live["server"] = server
        QtCore.QCoreApplication.instance().aboutToQuit.connect(
            lambda: remove_session(path, token)
        )
        panel.notify("ready", "")
    except Exception as exc:
        App.Console.PrintError(
            "CAD Studio Live did not start: %s\n" % type(exc).__name__
        )
        panel.notify("failed", "the add-on could not start (%s)" % type(exc).__name__)
