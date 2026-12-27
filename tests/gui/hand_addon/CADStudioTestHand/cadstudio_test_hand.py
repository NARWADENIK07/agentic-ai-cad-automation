"""Test only: plays the person at the FreeCAD window (F57). Never installed.

Reads one word from ``<home>/hand.txt``, does it, and answers in ``<home>/hand.json``. Fixed words only.
"""

import json
import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore

HOME = os.environ.get("CADSTUDIO_LIVE_HOME", "")
timer = QtCore.QTimer()


def state(doc):
    body = doc.getObject("Body") if doc else None
    solid = body is not None and not body.Shape.isNull()
    return {
        "documents": len(App.listDocuments()),
        "objects": len(doc.Objects) if doc else 0,
        "undo": list(doc.UndoNames) if doc else [],
        "volume": body.Shape.Volume if solid else 0.0,
        "active": doc.Label if doc else "",
        "names": [o.Name for o in doc.Objects] if doc else [],
        "tabs": {
            d.Label: round(d.getObject("Body").Shape.BoundBox.ZLength, 3)
            for d in App.listDocuments().values()
            if d.getObject("Body")
        },
        "visible": sorted(
            o.Name for o in doc.Objects if o.ViewObject and o.ViewObject.Visibility
        )
        if doc
        else [],
        "in_edit": bool(doc and Gui.getDocument(doc.Name).getInEdit()),
    }


def act(word):
    doc = App.ActiveDocument
    if word == "edit":
        doc.openTransaction("By hand")
        doc.addObject("App::FeaturePython", "ByHand")
        doc.commitTransaction()
    elif word == "close":
        App.closeDocument(doc.Name)
        doc = None
    elif word == "undo":
        while doc.UndoCount:
            doc.undo()
    elif word == "redo":
        while doc.RedoCount:
            doc.redo()
    elif word == "picture":
        Gui.updateGui()
        Gui.getMainWindow().grab().save(os.path.join(HOME, "picture.png"))
    elif word == "quit":
        QtCore.QTimer.singleShot(200, lambda: os._exit(0))
    return state(doc)


def look():
    path = os.path.join(HOME, "hand.txt")
    if not os.path.exists(path):
        return
    with open(path) as handle:
        word = handle.read().strip()
    os.remove(path)
    try:
        answer = act(word)
    except Exception as exc:
        answer = {"failed": repr(exc)}
    with open(os.path.join(HOME, "hand.new"), "w") as handle:
        json.dump(answer, handle)
    os.replace(os.path.join(HOME, "hand.new"), os.path.join(HOME, "hand.json"))


def schedule():
    if HOME:
        timer.timeout.connect(look)
        timer.start(50)
