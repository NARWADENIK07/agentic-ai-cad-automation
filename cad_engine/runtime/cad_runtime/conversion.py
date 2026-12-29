"""STEP, IGES, STL and preview files (F10, F17, F22)."""

import json
import math
import os

from .common import (
    BODY_NAME,
    DEFAULT_LINEAR_TOL_MM,
    DEFAULT_VOLUME_REL_TOL,
    PROTOCOL_VERSION,
    _Failure,
    _within,
    _write_response,
)
from .documents import _close_document, _open_document, _written_files
from .inspection import _shape_facts
from .validation import _check, _exact_box, _report


_EXPORT_FORMATS = {
    "STEP": (".step", ".stp"),
    "IGES": (".iges", ".igs"),
    "STL": (".stl",),
}

MESH_VOLUME_REL_TOL = (
    0.005  # STL is a tessellation: volume is only approximately preserved
)

MAX_IMPORT_FACES = 200000


def _compare_facts(before, after, linear_tol, volume_rel):
    """Round-trip checks: bounding box, volume and solid count, before and after."""
    checks = []
    for axis, b, a in zip("xyz", before["bbox_mm"]["size"], after["bbox_mm"]["size"]):
        checks.append(
            _check(
                "bbox_" + axis,
                "dimension",
                b,
                a,
                linear_tol,
                "mm",
                abs(a - b) <= linear_tol,
            )
        )
    allowed = max(before["volume_mm3"] * volume_rel, 1e-6)
    checks.append(
        _check(
            "volume",
            "volume",
            before["volume_mm3"],
            after["volume_mm3"],
            allowed,
            "mm3",
            abs(after["volume_mm3"] - before["volume_mm3"]) <= allowed,
        )
    )
    checks.append(
        _check(
            "solid_count",
            "count",
            before["solid_count"],
            after["solid_count"],
            0,
            "",
            before["solid_count"] == after["solid_count"],
        )
    )
    return checks


def _recover_solid(shape):
    """IGES carries faces, not solids: close them into a solid when they form one watertight shell.

    Returns (shape_with_solid_or_None, recovered: bool). Never invents geometry: an open shell fails.
    """
    import Part

    if shape.Solids:
        return shape, False
    faces = shape.Faces
    if not faces or len(faces) > MAX_IMPORT_FACES:
        return None, False
    try:
        shell = Part.Shell(faces)
        if shell.isNull() or not shell.isClosed():
            sewn = Part.Shape(shape)
            sewn.sewShape()
            shells = sewn.Shells
            shell = shells[0] if len(shells) == 1 else None
        if shell is None or not shell.isClosed():
            return None, False
        solid = Part.Solid(shell)
        if solid.Volume < 0:
            solid.reverse()
        if solid.isNull() or not solid.isValid() or solid.Volume <= 0:
            return None, False
        return solid, True
    except Exception:
        return None, False


def _check_export_file(fmt, target):
    """Header and size checks on the written file; raises ``_Failure(EXPORT_FAILED)``."""
    if not os.path.isfile(target) or os.path.getsize(target) == 0:
        raise _Failure("EXPORT_FAILED", "FreeCAD wrote no %s file." % fmt)
    with open(target, "rb") as handle:
        head = handle.read(120)
    if fmt == "STEP":
        ok = head.lstrip().startswith(b"ISO-10303-21")
    elif fmt == "IGES":
        with open(target, "r", encoding="latin-1") as handle:
            lines = [ln for ln in handle.read().splitlines() if ln.strip()]
        ok = (
            bool(lines)
            and len(lines[0]) >= 73
            and lines[0][72] == "S"
            and len(lines[-1]) >= 73
            and lines[-1][72] == "T"
        )
    else:  # STL: ascii or binary with a consistent triangle count
        import struct

        size = os.path.getsize(target)
        if head.lstrip().startswith(b"solid") and b"facet" in open(target, "rb").read(
            2000
        ):
            ok = True
        else:
            ok = size >= 84 and size == 84 + 50 * struct.unpack("<I", head[80:84])[0]
    if not ok:
        raise _Failure(
            "EXPORT_FAILED", "The exported file is not a valid %s file." % fmt
        )


def _export_geometry(App, request, response_path):
    """Export the model of the source document to STEP, IGES or STL and read it back (F10, F22).

    The source is opened and never saved. The Body (or the last solid object of a Part or
    imported document) is written to ``document_path``. The file is checked (header, size)
    and re-read; bounding box, volume and solid count are compared with the original within
    the tolerances. STL is a mesh: its volume tolerance is looser and the result says
    ``mesh: true, exact: false``. A failed check removes the file and is ``EXPORT_FAILED``.
    """
    import Part

    fmt = str((request.get("params") or {}).get("format", "STEP")).upper()
    if fmt not in _EXPORT_FORMATS:
        raise _Failure(
            "EXPORT_UNSUPPORTED",
            "Export format %s is not supported." % fmt,
            {"supported": sorted(_EXPORT_FORMATS)},
        )
    source = request.get("source_document_path")
    target = request["document_path"]
    workspace = request["workspace_root"]
    if source is None or not (_within(workspace, source) and os.path.isfile(source)):
        raise _Failure(
            "DOCUMENT_NOT_FOUND", "The source document does not exist in the workspace."
        )
    if not _within(workspace, target) or not target.lower().endswith(
        _EXPORT_FORMATS[fmt]
    ):
        raise _Failure(
            "INVALID_PARAMETERS",
            "Export path is outside the workspace or has the wrong extension.",
        )
    if os.path.exists(target):
        raise _Failure(
            "CONFLICT", "Export file already exists; it is never overwritten."
        )
    tol = request.get("tolerances") or {}
    linear_tol = float(tol.get("linear_mm", DEFAULT_LINEAR_TOL_MM))
    volume_rel = float(tol.get("volume_relative", DEFAULT_VOLUME_REL_TOL))
    mesh = fmt == "STL"
    if mesh:
        volume_rel = max(
            volume_rel,
            float(
                (request.get("params") or {}).get(
                    "mesh_volume_relative", MESH_VOLUME_REL_TOL
                )
            ),
        )
    doc = _open_document(App, source)
    written = False
    try:
        body = doc.getObject(BODY_NAME)
        if body is not None:
            obj = body
        else:
            shaped = [
                o
                for o in doc.Objects
                if hasattr(o, "Shape") and not o.Shape.isNull() and o.Shape.Solids
            ]
            if not shaped:
                raise _Failure(
                    "EXPORT_FAILED", "The document holds no solid to export."
                )
            obj = shaped[-1]
        shape = obj.Shape
        if shape.isNull() or not shape.Solids:
            raise _Failure("EXPORT_FAILED", "The document holds no solid to export.")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        written = True
        _written_files.append(target)
        warnings = []
        if mesh:
            import Mesh

            box = shape.BoundBox
            deflection = max(box.DiagonalLength * 0.001, 0.005)
            Mesh.Mesh(shape.tessellate(deflection)).write(target)
            _check_export_file(fmt, target)
            back = Mesh.Mesh(target)
            after = {
                "bbox_mm": {
                    "min": [back.BoundBox.XMin, back.BoundBox.YMin, back.BoundBox.ZMin],
                    "max": [back.BoundBox.XMax, back.BoundBox.YMax, back.BoundBox.ZMax],
                    "size": [
                        back.BoundBox.XLength,
                        back.BoundBox.YLength,
                        back.BoundBox.ZLength,
                    ],
                },
                "volume_mm3": abs(back.Volume),
                "solid_count": len(back.getSeparateComponents()),
            }
            if not back.isSolid():
                warnings.append(
                    {
                        "code": "MESH_NOT_WATERTIGHT",
                        "message": "The STL mesh is not a closed solid.",
                    }
                )
        else:
            Part.export([obj], target)
            _check_export_file(fmt, target)
            reread = Part.read(target)
            recovered = False
            if fmt == "IGES":
                reread, recovered = _recover_solid(reread)
                if reread is None:
                    raise _Failure(
                        "EXPORT_FAILED",
                        "The exported IGES faces do not close into a solid.",
                    )
            after = _shape_facts(reread)
            if recovered:
                warnings.append(
                    {
                        "code": "IGES_SOLID_RECOVERED",
                        "message": "IGES stores faces; the solid was closed from them on re-read.",
                    }
                )
        # The mesh of a round part is smaller than the part, so an STL is compared with the box of the mesh:
        # that is what the plain box gives once the shape has one (D-097, point 2; open issue F22-STL-SIZE).
        before = _shape_facts(shape, shape.BoundBox if mesh else None)
        checks = _compare_facts(before, after, linear_tol, volume_rel)
        status = "pass" if all(c["status"] == "pass" for c in checks) else "fail"
        round_trip = {
            "format": fmt,
            "before": before,
            "after": after,
            "checks": checks,
            "status": status,
            "mesh": mesh,
            "exact": not mesh,
        }
        if status != "pass":
            raise _Failure(
                "EXPORT_FAILED",
                "The exported %s does not reproduce the model." % fmt,
                {
                    "round_trip": round_trip,
                    "volume_mm3": before["volume_mm3"],
                    "reimported_volume_mm3": after["volume_mm3"],
                },
            )
        data = {
            "operation": request.get("operation"),
            "format": fmt,
            "file": target,
            "size_bytes": os.path.getsize(target),
            "round_trip": round_trip,
            # kept from F10 (export_step callers)
            "volume_mm3": before["volume_mm3"],
            "reimported_volume_mm3": after["volume_mm3"],
            "solid_count": after["solid_count"],
        }
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": data,
                "error": None,
                "warnings": warnings,
                "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
            },
        )
    except BaseException:
        if written and os.path.exists(target):
            try:
                os.remove(
                    target
                )  # a file that failed verification is never left behind
            except OSError:
                pass
        raise
    finally:
        try:
            _close_document(App, doc.Name)
        except Exception:
            pass


def _import_geometry(App, request, response_path):
    """Read a STEP or IGES file into a new history-free document (F22).

    ``source_document_path`` is the geometry file (inside the workspace); ``document_path`` is the
    new ``.FCStd``: one ``Part::Feature`` named ``ImportedShape``, no Body, and ``doc.Meta`` keys
    that say ``cadstudio_feature_history=none``. IGES faces are closed into a solid only when they
    form one watertight shell. Unreadable, empty or solid-less files are ``IMPORT_FAILED`` and
    write no document.
    """
    import hashlib

    import Part

    params = request.get("params") or {}
    fmt = str(params.get("format", "")).upper()
    if fmt not in ("STEP", "IGES"):
        raise _Failure(
            "IMPORT_FAILED",
            "Import format %s is not supported." % fmt,
            {"reason": "unsupported_format"},
        )
    source = request.get("source_document_path")
    target = request["document_path"]
    workspace = request["workspace_root"]
    if source is None or not (_within(workspace, source) and os.path.isfile(source)):
        raise _Failure(
            "IMPORT_FAILED",
            "The file to import does not exist in the workspace.",
            {"reason": "unreadable"},
        )
    if not _within(workspace, target):
        raise _Failure("INVALID_PARAMETERS", "Document path is outside the workspace.")
    if os.path.exists(target):
        raise _Failure("CONFLICT", "Document already exists; it is never overwritten.")
    if os.path.getsize(source) == 0:
        raise _Failure("IMPORT_FAILED", "The file is empty.", {"reason": "empty"})
    tol = request.get("tolerances") or {}
    with open(source, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    try:
        shape = Part.read(source)
    except Exception as exc:
        raise _Failure(
            "IMPORT_FAILED",
            "FreeCAD could not read the %s file." % fmt,
            {"reason": "unreadable", "detail": str(exc)[:200]},
        )
    if shape is None or shape.isNull() or not shape.Faces:
        raise _Failure(
            "IMPORT_FAILED", "The file holds no geometry.", {"reason": "no_solid"}
        )
    if len(shape.Faces) > MAX_IMPORT_FACES:
        raise _Failure(
            "IMPORT_FAILED",
            "The file has too many faces.",
            {"reason": "too_large", "faces": len(shape.Faces)},
        )
    warnings = []
    shape, recovered = _recover_solid(shape)
    if shape is None:
        raise _Failure(
            "IMPORT_FAILED",
            "The file holds no closed solid (surfaces or an open shell only).",
            {"reason": "no_solid"},
        )
    if recovered:
        warnings.append(
            {
                "code": "IGES_SOLID_RECOVERED",
                "message": "The solid was closed from imported faces.",
            }
        )
    if len(shape.Solids) > 1:
        warnings.append(
            {
                "code": "MULTIPLE_SOLIDS",
                "message": "The file holds %d solids; they are kept as one shape."
                % len(shape.Solids),
            }
        )
    doc = App.newDocument("Imported")
    try:
        obj = doc.addObject("Part::Feature", "ImportedShape")
        obj.Shape = shape
        doc.recompute()
        shape = obj.Shape
        facts = _shape_facts(shape)
        checks = [
            _check("object_exists", "state", True, True, None, "", True),
            _check(
                "shape_present",
                "state",
                True,
                not shape.isNull(),
                None,
                "",
                not shape.isNull(),
            ),
            _check(
                "shape_valid",
                "state",
                True,
                bool(shape.isValid()),
                None,
                "",
                bool(shape.isValid()),
            ),
            _check(
                "solid_count",
                "count",
                ">=1",
                facts["solid_count"],
                0,
                "",
                facts["solid_count"] >= 1,
            ),
            _check(
                "volume_positive",
                "volume",
                ">0",
                facts["volume_mm3"],
                0,
                "mm3",
                facts["volume_mm3"] > 0,
            ),
        ]
        report = _report(checks)
        if report["status"] != "pass":
            raise _Failure(
                "IMPORT_FAILED",
                "The imported shape is not a valid solid.",
                {"reason": "invalid_shape", "validation": report},
            )
        doc.Meta = {
            "cadstudio_feature_history": "none",
            "cadstudio_source_format": fmt,
            "cadstudio_source_sha256": digest,
        }
        os.makedirs(os.path.dirname(target), exist_ok=True)
        doc.saveAs(target)
        data = {
            "operation": "import_geometry",
            "file": target,
            "object_name": obj.Name,
            "object_count": len(doc.Objects),
            "feature_history": "none",
            "source_format": fmt,
            "source_sha256": digest,
            "units": "mm",
            "geometry": dict(facts, valid=True),
            "validation": report,
        }
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": data,
                "error": None,
                "warnings": warnings,
                "diagnostics": {
                    "freecad_version": ".".join(App.Version()[:3]),
                    "tolerances": tol,
                },
            },
        )
    finally:
        try:
            _close_document(App, doc.Name)
        except Exception:
            pass


PREVIEW_MAX_TRIANGLES = 200000


def _glb_bytes(triangles, bounds_min, bounds_max):
    """Binary glTF 2.0 for one triangle soup: flat normals, millimetres, Z up (F17).

    glTF itself defines Y up and metres; the asset says otherwise in ``extras`` and the
    viewer follows it, so vertex values equal the CAD bounding box exactly.
    """
    import struct

    positions = bytearray()
    normals = bytearray()
    for a, b, c in triangles:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        n = struct.pack("<3f", nx / length, ny / length, nz / length)
        for point in (a, b, c):
            positions += struct.pack("<3f", point[0], point[1], point[2])
            normals += n
    count = len(triangles) * 3
    document = {
        "asset": {
            "version": "2.0",
            "generator": "cadstudio-preview",
            "extras": {
                "units": "mm",
                "up": "Z",
                "purpose": "preview mesh, not the editable model",
            },
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [
            {"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "mode": 4}]}
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": count,
                "type": "VEC3",
                "min": list(bounds_min),
                "max": list(bounds_max),
            },
            {"bufferView": 1, "componentType": 5126, "count": count, "type": "VEC3"},
        ],
        "bufferViews": [
            {
                "buffer": 0,
                "byteOffset": 0,
                "byteLength": len(positions),
                "target": 34962,
            },
            {
                "buffer": 0,
                "byteOffset": len(positions),
                "byteLength": len(normals),
                "target": 34962,
            },
        ],
        "buffers": [{"byteLength": len(positions) + len(normals)}],
    }
    text = json.dumps(document, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)
    binary = bytes(positions) + bytes(normals)  # both parts are multiples of 4 bytes
    total = 12 + 8 + len(text) + 8 + len(binary)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(text), b"JSON")
        + text
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )


def _export_preview(App, request, response_path):
    """Tessellate the model of the source document into a GLB preview mesh (F17).

    The source is opened and never saved. The mesh is a derived view for display; the
    document stays the source of truth. A model above ``max_triangles`` is refused with
    ``EXPORT_FAILED`` and ``details.reason == "preview_too_large"`` (nothing is written).
    """
    source = request.get("source_document_path")
    target = request["document_path"]
    workspace = request["workspace_root"]
    params = request.get("params") or {}
    limit = int(params.get("max_triangles", PREVIEW_MAX_TRIANGLES))
    if source is None or not (_within(workspace, source) and os.path.isfile(source)):
        raise _Failure(
            "DOCUMENT_NOT_FOUND", "The source document does not exist in the workspace."
        )
    if not _within(workspace, target) or not target.lower().endswith(".glb"):
        raise _Failure("INVALID_PARAMETERS", "Export path is outside the workspace.")
    if os.path.exists(target):
        raise _Failure(
            "CONFLICT", "Export file already exists; it is never overwritten."
        )
    doc = _open_document(App, source)
    try:
        body = doc.getObject(BODY_NAME)
        if body is not None:
            shape = body.Shape
        else:
            shaped = [
                o
                for o in doc.Objects
                if hasattr(o, "Shape") and not o.Shape.isNull() and o.Shape.Solids
            ]
            shape = shaped[-1].Shape if shaped else None
        if shape is None or shape.isNull() or not shape.Solids:
            raise _Failure("EXPORT_FAILED", "The document holds no solid to preview.")
        deflection = max(shape.BoundBox.DiagonalLength * 0.002, 0.01)
        points, facets = shape.tessellate(deflection)
        if len(facets) > limit:
            raise _Failure(
                "EXPORT_FAILED",
                "The model is too detailed for a preview mesh.",
                {
                    "reason": "preview_too_large",
                    "triangles": len(facets),
                    "limit": limit,
                },
            )
        if not facets:
            raise _Failure("EXPORT_FAILED", "Tessellation produced no triangles.")
        xyz = [(p.x, p.y, p.z) for p in points]
        triangles = [(xyz[i], xyz[j], xyz[k]) for i, j, k in facets]
        lows = [min(p[axis] for p in xyz) for axis in range(3)]
        highs = [max(p[axis] for p in xyz) for axis in range(3)]
        blob = _glb_bytes(triangles, lows, highs)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        _written_files.append(target)
        with open(target, "wb") as handle:
            handle.write(blob)
        box = _exact_box(shape)
        data = {
            "operation": "export_preview",
            "file": target,
            "size_bytes": len(blob),
            "triangle_count": len(facets),
            "deflection_mm": deflection,
            "bounds_mm": {"min": lows, "max": highs},
            "bounding_box_mm": {
                "min": [box.XMin, box.YMin, box.ZMin],
                "max": [box.XMax, box.YMax, box.ZMax],
            },
        }
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": data,
                "error": None,
                "warnings": [],
                "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
            },
        )
    finally:
        try:
            _close_document(App, doc.Name)
        except Exception:
            pass
