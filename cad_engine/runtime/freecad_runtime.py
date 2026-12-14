"""FreeCAD runtime script (CONTRACTS C13, C14). Runs INSIDE FreeCAD's own Python.

Launched as ``freecadcmd freecad_runtime.py`` with the environment variable
``CADSTUDIO_REQUEST_FILE`` set to the request path. Reads the
request file, runs one registered handler, validates the resulting geometry
and writes ``response.json`` next to the request. It never imports anything
from this repository (FreeCAD's Python is a different interpreter) and it
only runs handlers listed in ``HANDLERS``; request text is never executed.

Units: millimetres, mm^2, mm^3.

How to add an operation handler
-------------------------------
1. Write ``def _handle_xxx(doc, params) -> tuple[obj, Expectation]`` below.
   It adds one object to ``doc`` and returns it with the expected bounding
   box (mm) and volume (mm^3).
2. Register it in ``HANDLERS``.
3. Add the matching app-side schema in ``cad_engine/executor/primitives.py``.
"""

import json
import math
import os
import sys
import traceback

PROTOCOL_VERSION = 1
DEFAULT_LINEAR_TOL_MM = 0.01
DEFAULT_VOLUME_REL_TOL = 1e-4


def _write_response(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    os.replace(tmp, path)


def _failure(code, message, details=None):
    return {
        "protocol_version": PROTOCOL_VERSION,
        "ok": False,
        "data": None,
        "error": {"code": code, "message": message, "details": details or {}},
        "warnings": [],
        "diagnostics": {},
    }


# ---------------------------------------------------------------- handlers
# Each handler returns (object, expectation). expectation is a dict:
# {"bbox": (x, y, z), "volume": v}, all in mm / mm^3.


def _positive(params, key, upper=100000.0):
    value = float(params[key])
    if not (math.isfinite(value) and 0 < value <= upper):
        raise ValueError("%s must be in (0, %g]." % (key, upper))
    return value


def _handle_box(doc, params):
    length, width, height = (
        _positive(params, "length"),
        _positive(params, "width"),
        _positive(params, "height"),
    )
    obj = doc.addObject("Part::Box", "Box")
    obj.Length, obj.Width, obj.Height = length, width, height
    return obj, {"bbox": (length, width, height), "volume": length * width * height}


def _handle_cylinder(doc, params):
    radius, height = _positive(params, "radius"), _positive(params, "height")
    obj = doc.addObject("Part::Cylinder", "Cylinder")
    obj.Radius, obj.Height = radius, height
    return obj, {
        "bbox": (2 * radius, 2 * radius, height),
        "volume": math.pi * radius**2 * height,
    }


def _handle_sphere(doc, params):
    radius = _positive(params, "radius")
    obj = doc.addObject("Part::Sphere", "Sphere")
    obj.Radius = radius
    return obj, {
        "bbox": (2 * radius, 2 * radius, 2 * radius),
        "volume": 4.0 / 3.0 * math.pi * radius**3,
    }


def _handle_cone(doc, params):
    radius, height = _positive(params, "base_radius"), _positive(params, "height")
    obj = doc.addObject("Part::Cone", "Cone")
    obj.Radius1, obj.Radius2, obj.Height = radius, 0.0, height
    return obj, {
        "bbox": (2 * radius, 2 * radius, height),
        "volume": math.pi * radius**2 * height / 3.0,
    }


HANDLERS = {
    "create_box": _handle_box,
    "create_cylinder": _handle_cylinder,
    "create_sphere": _handle_sphere,
    "create_cone": _handle_cone,
}


# --------------------------------------------------------------- validator


def _check(check_id, kind, expected, measured, tolerance, unit, passed, message=""):
    return {
        "id": check_id,
        "type": kind,
        "expected": expected,
        "measured": measured,
        "tolerance": tolerance,
        "unit": unit,
        "status": "pass" if passed else "fail",
        "message": message,
    }


def validate_object(doc, obj, expectation, linear_tol, volume_rel):
    """Return a C14 report for one created object. Geometric checks only."""
    checks = []
    exists = doc.getObject(obj.Name) is not None
    checks.append(_check("object_exists", "state", True, exists, None, "", exists))

    state = list(obj.State)
    recompute_ok = "Invalid" not in state
    checks.append(
        _check(
            "recompute_ok", "state", True, recompute_ok, None, "", recompute_ok,
            "" if recompute_ok else "object state: %s" % ",".join(state),
        )
    )

    shape = obj.Shape
    has_shape = not shape.isNull()
    checks.append(_check("shape_present", "state", True, has_shape, None, "", has_shape))
    if has_shape:
        valid = bool(shape.isValid())
        checks.append(_check("shape_valid", "state", True, valid, None, "", valid))
        solids = len(shape.Solids)
        checks.append(
            _check("solid_count", "count", 1, solids, 0, "", solids == 1)
        )
        box = shape.BoundBox
        for axis, measured, want in zip(
            ("x", "y", "z"),
            (box.XLength, box.YLength, box.ZLength),
            expectation["bbox"],
        ):
            checks.append(
                _check(
                    "bbox_" + axis, "dimension", want, measured, linear_tol, "mm",
                    abs(measured - want) <= linear_tol,
                )
            )
        want_v = expectation["volume"]
        vol_tol = abs(want_v) * volume_rel
        checks.append(
            _check(
                "volume", "volume", want_v, shape.Volume, vol_tol, "mm^3",
                abs(shape.Volume - want_v) <= vol_tol,
            )
        )
    status = "pass" if all(c["status"] == "pass" for c in checks) else "fail"
    return {"status": status, "checks": checks}


# -------------------------------------------------------------------- main


def _within(root, path):
    root = os.path.realpath(root)
    path = os.path.realpath(path)
    return os.path.commonpath([root, path]) == root


def run(request_path):
    response_path = os.path.join(os.path.dirname(request_path), "response.json")
    doc = None
    try:
        import FreeCAD as App  # available only inside FreeCAD

        with open(request_path, "r", encoding="utf-8") as handle:
            request = json.load(handle)
        if request.get("protocol_version") != PROTOCOL_VERSION:
            _write_response(response_path, _failure("INVALID_OPERATION", "Unsupported protocol version."))
            return
        handler = HANDLERS.get(request.get("operation"))
        if handler is None:
            _write_response(response_path, _failure("UNKNOWN_OPERATION", "Operation is not registered."))
            return
        document_path = request["document_path"]
        if not _within(request["workspace_root"], document_path):
            _write_response(response_path, _failure("INVALID_PARAMETERS", "Document path is outside the workspace."))
            return
        if os.path.exists(document_path):
            _write_response(response_path, _failure("CONFLICT", "Document already exists; it is never overwritten."))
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
                    _failure("GEOMETRY_VALIDATION_FAILED", "Geometry validation failed."),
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
                        "bounding_box_mm": {"x": box.XLength, "y": box.YLength, "z": box.ZLength},
                    },
                    "validation": report,
                },
                "error": None,
                "warnings": [],
                "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
            },
        )
    except Exception as exc:  # reported to the app; traceback stays in stderr
        sys.stderr.write(traceback.format_exc())
        _write_response(response_path, _failure("EXECUTION_FAILED", str(exc)[:300]))
    finally:
        if doc is not None:
            try:
                import FreeCAD as App

                App.closeDocument(doc.Name)
            except Exception:
                pass


# The request path arrives in an environment variable, not argv: FreeCAD tries
# to open every command-line argument as a document. A plain import (unit
# tests) has no variable set and therefore runs nothing.
if os.environ.get("CADSTUDIO_REQUEST_FILE"):
    run(os.path.abspath(os.environ["CADSTUDIO_REQUEST_FILE"]))
