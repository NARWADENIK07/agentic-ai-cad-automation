"""The small panel in FreeCAD's window: state, steps and the pause between steps (F57)."""

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore, QtWidgets

SETTINGS = "User parameter:BaseApp/Preferences/Mod/CADStudioLive"
DEFAULT_PAUSE_MS = 400
MAX_PAUSE_MS = 5000


def pause_ms():
    value = App.ParamGet(SETTINGS).GetInt("PauseMs", DEFAULT_PAUSE_MS)
    return min(max(value, 0), MAX_PAUSE_MS)


class Panel:
    def __init__(self):
        self.status = QtWidgets.QLabel("Starting")
        self.status.setWordWrap(True)
        self.steps = QtWidgets.QListWidget()
        pause = QtWidgets.QSpinBox()
        pause.setRange(0, MAX_PAUSE_MS)
        pause.setSingleStep(100)
        pause.setSuffix(" ms")
        pause.setValue(pause_ms())
        pause.valueChanged.connect(
            lambda value: App.ParamGet(SETTINGS).SetInt("PauseMs", int(value))
        )
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Pause between steps"))
        row.addWidget(pause)
        body = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(body)
        layout.addWidget(self.status)
        layout.addWidget(self.steps)
        layout.addLayout(row)
        self.dock = QtWidgets.QDockWidget("CAD Studio Live", Gui.getMainWindow())
        self.dock.setObjectName("CADStudioLive")
        self.dock.setWidget(body)
        Gui.getMainWindow().addDockWidget(
            QtCore.Qt.DockWidgetArea.RightDockWidgetArea, self.dock
        )

    def notify(self, kind, text):
        """Called by the session. ``text`` is an operation, a check count or a safe message, never message content."""
        if kind == "begin":
            self.steps.clear()
            self.status.setText("Drawing an approved plan")
        elif kind == "drawing":
            self.status.setText("Drawing: %s" % text)
        elif kind == "done":
            self.steps.addItem(text)
        elif kind == "end":
            self.status.setText("Done. Ready for the next plan.")
        elif kind == "stopped":
            self.steps.addItem("Stopped: %s" % text)
            self.status.setText("Stopped. Ready for the next plan.")
        elif kind == "showing":
            self.steps.clear()
            self.status.setText("Showing %s" % text)
        elif kind == "shown":
            self.status.setText("Showing %s. Ready." % text)
        elif kind == "ready":
            self.status.setText("Ready")
        elif kind == "failed":
            self.status.setText("Not available: %s" % text)
        if kind in ("refused", "error"):
            App.Console.PrintLog("CAD Studio Live: %s (%s)\n" % (kind, text))
