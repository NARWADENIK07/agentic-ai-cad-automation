"""F57 spike, FreeCAD side. A PROTOTYPE to copy ideas from, not the add-on.

Runs inside FreeCAD's GUI and draws the steps of an approved plan in an open window, using the
registered handlers of ``cad_engine/runtime/freecad_runtime.py``. Standard library and Qt only:
FreeCAD's own Python has no pydantic, websockets or mcp.

Missing on purpose (section 3 of the F57 spec asks for them): replay by operation id, detection of
edits by the user, a closed document, cancel, frame limits, the panel, and a fixed save folder.
"""

import hmac
import importlib.util
import json
import os
import secrets
import sys
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore, QtNetwork

SESSION_FILE = os.environ["LIVE_SESSION_FILE"]
SHOTS = os.environ.get("LIVE_SHOTS")

_spec = importlib.util.spec_from_file_location(
    "cad_runtime", os.environ["LIVE_RUNTIME"]
)
runtime = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runtime)


class LiveServer:
    """One loopback socket. Qt delivers its signals on the GUI thread, so handlers run there too."""

    def __init__(self):
        self.documents = {}  # name of a finished step -> the open document
        self.count = 0
        self.token = secrets.token_urlsafe(32)
        self.server = QtNetwork.QTcpServer()
        loopback = QtNetwork.QHostAddress(QtNetwork.QHostAddress.LocalHost)
        if not self.server.listen(loopback, 0):
            raise RuntimeError(self.server.errorString())
        self.server.newConnection.connect(self.accept)
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        with os.fdopen(os.open(SESSION_FILE, flags, 0o600), "w") as handle:
            json.dump({"port": self.server.serverPort(), "token": self.token}, handle)

    def accept(self):
        socket = self.server.nextPendingConnection()
        socket.readyRead.connect(lambda: self.read(socket))

    def read(self, socket):
        while socket.canReadLine():
            try:
                answer = self.handle(json.loads(bytes(socket.readLine().data())))
            except runtime._Failure as failure:
                answer = {"ok": False, "code": failure.code, "message": failure.message}
            except Exception as exc:
                sys.stderr.write(traceback.format_exc())
                answer = {
                    "ok": False,
                    "code": "EXECUTION_FAILED",
                    "message": str(exc)[:300],
                }
            socket.write((json.dumps(answer) + "\n").encode())
            socket.flush()

    def handle(self, message):
        if not hmac.compare_digest(str(message.get("token", "")), self.token):
            return {
                "ok": False,
                "code": "AUTHENTICATION_REQUIRED",
                "message": "Bad token.",
            }
        operation = message["operation"]
        if operation == "_quit":
            QtCore.QTimer.singleShot(100, lambda: os._exit(0))
            return {"ok": True}
        if operation not in runtime.MODEL_HANDLERS:
            return {
                "ok": False,
                "code": "UNKNOWN_OPERATION",
                "message": "Not registered.",
            }
        if message.get("source"):
            doc = self.documents[message["source"]]
        else:
            doc = App.newDocument("AI_part")
            doc.UndoMode = 1
            Gui.activateWorkbench("PartDesignWorkbench")
        ctx = {
            "warnings": [],
            "workspace": "",
            "linear_tol": 0.01,
            "volume_rel": 1e-4,
        }
        doc.openTransaction("AI: " + operation)
        try:
            data = runtime.MODEL_HANDLERS[operation](App, doc, message["params"], ctx)
        except Exception:
            doc.abortTransaction()
            doc.recompute()
            raise
        doc.commitTransaction()
        doc.saveCopy(message["save_to"])
        self.documents[message["target"]] = doc
        self.show(operation)
        return {"ok": True, "data": data, "warnings": ctx["warnings"]}

    def show(self, operation):
        view = Gui.activeDocument().activeView()
        view.viewIsometric()
        view.fitAll()
        Gui.updateGui()
        self.count += 1
        if SHOTS:
            name = "%d_%s.png" % (self.count, operation)
            Gui.getMainWindow().grab().save(os.path.join(SHOTS, name))


def start():
    global live  # keep a reference, otherwise Qt drops the server
    live = LiveServer()


QtCore.QTimer.singleShot(2000, start)
