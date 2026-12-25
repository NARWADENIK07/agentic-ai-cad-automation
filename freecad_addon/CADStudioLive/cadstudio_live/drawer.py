"""Draws one step in an open FreeCAD document with the registered handlers of ``freecad_runtime.py`` (F57).

This is the only module that changes a document. Each step is one undo entry. A sketch is shown in FreeCAD's sketch
editor, because only the editor shows its dimensions; the copy for the app is saved before that.
"""

import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore

from .session import Refusal

LABEL = "CAD Studio part"
CAMERA_MS = 350  # the sketch editor turns the camera first; a zoom during that is lost


class FreeCADDrawer:
    def __init__(self, runtime):
        self.runtime = runtime  # the module with the registered handlers

    @staticmethod
    def version():
        return ".".join(App.Version()[:3])

    # ----------------------------------------------------------- documents
    def new_document(self):
        doc = App.newDocument("CADStudioPart")
        doc.Label = LABEL
        doc.UndoMode = 1
        try:
            Gui.activateWorkbench("PartDesignWorkbench")
        except Exception:
            pass  # only the toolbars differ
        return {"name": doc.Name, "uid": str(doc.Uid)}

    @staticmethod
    def _document(handle):
        doc = App.listDocuments().get(handle["name"])
        return doc if doc is not None and str(doc.Uid) == handle["uid"] else None

    def is_open(self, handle):
        return self._document(handle) is not None

    def snapshot(self, handle):
        """What must be the same before the next step: the undo entries, the objects and the sketches."""
        doc = self._document(handle)
        return {
            "undo": [int(doc.UndoCount), list(doc.UndoNames)],
            "redo": int(doc.RedoCount),
            "objects": [[o.Name, o.TypeId] for o in doc.Objects],
            "sketches": [
                self._sketch(o)
                for o in doc.Objects
                if o.TypeId == "Sketcher::SketchObject"
            ],
        }

    @staticmethod
    def _sketch(sk):
        box = sk.Shape.BoundBox
        return [
            sk.Name,
            sk.GeometryCount,
            [[c.Type, c.Name, round(c.Value, 6)] for c in sk.Constraints],
            [round(v, 6) for v in (box.XMin, box.YMin, box.ZMin, box.XMax, box.YMax, box.ZMax)],
        ]  # fmt: skip

    # --------------------------------------------------------------- steps
    def draw(self, handle, operation, params, tolerances, path):
        """Run one handler and save a copy at ``path``. A failure leaves the document as it was."""
        doc = self._document(handle)
        if doc.HasPendingTransaction or Gui.getDocument(doc.Name).getInEdit():
            raise Refusal(
                "CONFLICT", "The document is being edited by hand during the run."
            )
        ctx = {
            "warnings": [],
            "workspace": "",
            "linear_tol": tolerances[0],
            "volume_rel": tolerances[1],
        }
        name = params.get("feature_id") or params.get("sketch_id") or ""
        doc.openTransaction(("AI: %s %s" % (operation, name)).strip())
        try:
            data = self.runtime.MODEL_HANDLERS[operation](App, doc, params, ctx)
            data["operation"] = operation
            if operation != "create_sketch":
                for obj in doc.Objects:
                    if obj.TypeId == "Sketcher::SketchObject":
                        obj.ViewObject.Visibility = False
            doc.saveCopy(path)
        except Exception as exc:
            doc.abortTransaction()
            doc.recompute()
            if os.path.exists(path):  # written by this step, so not complete
                os.remove(path)
            if isinstance(exc, self.runtime._Failure):
                raise Refusal(exc.code, exc.message, exc.details)
            raise
        return data, ctx["warnings"], len(doc.Objects)

    def show(self, handle, data):
        """Let the person see the step. True when the result needs a moment on the screen."""
        doc = self._document(handle)
        sketch = data.get("feature_type") == "sketch"
        try:
            gui = Gui.getDocument(doc.Name)
            if sketch:
                gui.setEdit(data["feature_id"])  # ``finish`` closes it
                QtCore.QTimer.singleShot(CAMERA_MS, lambda: self._zoom(handle))
            else:
                gui.activeView().viewIsometric()
                gui.activeView().fitAll()
        except Exception:
            pass  # the picture is not the result
        return sketch

    def _zoom(self, handle):
        doc = self._document(handle)
        try:
            if doc is not None and Gui.getDocument(doc.Name).getInEdit():
                Gui.getDocument(doc.Name).activeView().fitAll()
        except Exception:
            pass  # the picture is not the result

    def finish(self, handle):
        """Close the sketch editor and the undo entry of the step."""
        doc = self._document(handle)
        gui = Gui.getDocument(doc.Name)
        if gui.getInEdit():
            gui.resetEdit()  # also ends the undo entry
        if doc.HasPendingTransaction:
            doc.commitTransaction()
