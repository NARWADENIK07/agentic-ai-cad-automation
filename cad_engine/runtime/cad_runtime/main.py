"""One request: read it, run the registered operation, write the answer (CONTRACTS C13)."""

import json
import os
import sys
import traceback

from .common import (
    DEFAULT_LINEAR_TOL_MM,
    DEFAULT_VOLUME_REL_TOL,
    PROTOCOL_VERSION,
    _Failure,
    _failure,
    _within,
    _write_response,
)
from .conversion import (
    _export_geometry,
    _export_preview,
    _import_geometry,
)
from . import documents
from .documents import (
    _close_document,
    _open_document,
    _wait_for_techdraw,
    _written_files,
)
from .primitives import HANDLERS
from .registry import (
    MODEL_HANDLERS,
    _NEW_DOCUMENT_OPERATIONS,
    _READ_ONLY_MODEL_OPERATIONS,
)
from .validation import validate_object


def _run_modeling(App, request, response_path):
    operation = request["operation"]
    workspace = request["workspace_root"]
    read_only = operation in _READ_ONLY_MODEL_OPERATIONS
    source = request.get("source_document_path")
    document_path = request["document_path"]
    if read_only:
        source = source or document_path
    if source is not None and not (
        _within(workspace, source) and os.path.isfile(source)
    ):
        raise _Failure(
            "DOCUMENT_NOT_FOUND", "The source document does not exist in the workspace."
        )
    if operation not in _NEW_DOCUMENT_OPERATIONS and source is None:
        raise _Failure(
            "MISSING_REQUIRED_PARAMETER", "This operation needs a source document."
        )
    if not read_only:
        if not _within(workspace, document_path):
            raise _Failure(
                "INVALID_PARAMETERS", "Document path is outside the workspace."
            )
        if os.path.exists(document_path):
            raise _Failure(
                "CONFLICT", "Document already exists; it is never overwritten."
            )
    tol = request.get("tolerances") or {}
    ctx = {
        "warnings": [],
        "workspace": workspace,
        "linear_tol": float(tol.get("linear_mm", DEFAULT_LINEAR_TOL_MM)),
        "volume_rel": float(tol.get("volume_relative", DEFAULT_VOLUME_REL_TOL)),
    }
    doc = _open_document(App, source) if source else App.newDocument("Part")
    try:
        data = MODEL_HANDLERS[operation](App, doc, request["params"], ctx)
        _wait_for_techdraw(doc)
        if not read_only:
            os.makedirs(os.path.dirname(document_path), exist_ok=True)
            _written_files.append(document_path)
            doc.saveAs(document_path)
            data["file"] = document_path
            data["object_count"] = len(doc.Objects)
        data["operation"] = operation
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": data,
                "error": None,
                "warnings": ctx["warnings"],
                "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
            },
        )
    finally:
        try:
            _close_document(App, doc.Name)
        except Exception:
            pass


def _probe_runtime(App, request, response_path):
    """Report the FreeCAD version and which workbench modules import (F07, C8).

    Reads and writes no document. A module that fails to import is reported
    ``false``; nothing is assumed.
    """
    import importlib

    modules = {
        "part": "Part",
        "sketcher": "Sketcher",
        "partdesign": "PartDesign",
        "techdraw": "TechDraw",
        "assembly": "Assembly",
    }
    available = {}
    for key, name in modules.items():
        try:
            importlib.import_module(name)
            available[key] = True
        except Exception:
            available[key] = False
    _write_response(
        response_path,
        {
            "protocol_version": PROTOCOL_VERSION,
            "ok": True,
            "data": {
                "freecad_version": ".".join(App.Version()[:3]),
                "modules": available,
            },
            "error": None,
            "warnings": [],
            "diagnostics": {},
        },
    )


def run(request_path):
    response_path = os.path.join(os.path.dirname(request_path), "response.json")
    doc = None
    try:
        import FreeCAD as App  # available only inside FreeCAD

        with open(request_path, "r", encoding="utf-8") as handle:
            request = json.load(handle)
        if request.get("protocol_version") != PROTOCOL_VERSION:
            _write_response(
                response_path,
                _failure("INVALID_OPERATION", "Unsupported protocol version."),
            )
            return
        if request.get("operation") == "probe_runtime":
            _probe_runtime(App, request, response_path)
            return
        if request.get("operation") in ("export_step", "export_geometry"):
            if request.get("operation") == "export_step":
                request = dict(request, params={"format": "STEP"})
            _export_geometry(App, request, response_path)
            return
        if request.get("operation") == "import_geometry":
            _import_geometry(App, request, response_path)
            return
        if request.get("operation") == "export_preview":
            _export_preview(App, request, response_path)
            return
        if request.get("operation") in MODEL_HANDLERS:
            _run_modeling(App, request, response_path)
            return
        handler = HANDLERS.get(request.get("operation"))
        if handler is None:
            _write_response(
                response_path,
                _failure("UNKNOWN_OPERATION", "Operation is not registered."),
            )
            return
        document_path = request["document_path"]
        if not _within(request["workspace_root"], document_path):
            _write_response(
                response_path,
                _failure(
                    "INVALID_PARAMETERS", "Document path is outside the workspace."
                ),
            )
            return
        if os.path.exists(document_path):
            _write_response(
                response_path,
                _failure(
                    "CONFLICT", "Document already exists; it is never overwritten."
                ),
            )
            return
        tol = request.get("tolerances") or {}
        linear_tol = float(tol.get("linear_mm", DEFAULT_LINEAR_TOL_MM))
        volume_rel = float(tol.get("volume_relative", DEFAULT_VOLUME_REL_TOL))

        doc = App.newDocument("Part")
        obj, expectation = handler(doc, request["params"])
        doc.recompute()
        report = validate_object(doc, obj, expectation, linear_tol, volume_rel)
        if report["status"] != "pass":
            _write_response(
                response_path,
                dict(
                    _failure(
                        "GEOMETRY_VALIDATION_FAILED", "Geometry validation failed."
                    ),
                    data=None,
                    diagnostics={"validation": report},
                ),
            )
            return
        os.makedirs(os.path.dirname(document_path), exist_ok=True)
        doc.saveAs(document_path)
        box = obj.Shape.BoundBox
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": {
                    "operation": request["operation"],
                    "file": document_path,
                    "object_name": obj.Name,
                    "object_count": len(doc.Objects),
                    "geometry": {
                        "valid": True,
                        "solid_count": len(obj.Shape.Solids),
                        "volume_mm3": obj.Shape.Volume,
                        "bounding_box_mm": {
                            "x": box.XLength,
                            "y": box.YLength,
                            "z": box.ZLength,
                        },
                    },
                    "validation": report,
                },
                "error": None,
                "warnings": [],
                "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
            },
        )
    except _Failure as failure:
        _write_response(
            response_path,
            _failure(failure.code, failure.message[:300], failure.details),
        )
    except Exception as exc:  # reported to the app; traceback stays in stderr
        sys.stderr.write(traceback.format_exc())
        _write_response(response_path, _failure("EXECUTION_FAILED", str(exc)[:300]))
    finally:
        if doc is not None:
            try:
                import FreeCAD as App

                _close_document(App, doc.Name)
            except Exception:
                pass


def main(request_file):
    """Run the request. After a failed TechDraw wait the process ends here, with the document still open."""
    run(request_file)
    # Read from its module: the value is set while the request runs.
    if documents._techdraw_failure is not None:
        documents._end_after_failed_wait(
            os.path.join(os.path.dirname(request_file), "response.json")
        )
