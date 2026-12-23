"""Simulated drawing operations for ``MockAdapter`` (F24, ADR D-035).

A drawing is built from the scripted C15 inspection of its source document (``mock.inspections``): the
views are bounding-box outlines and holes, the dimension values come from that inspection. It runs the same
checks as the real path (``drawing_checks``, ``export_checks``) and writes no file. Everything it returns is
simulated; it proves wiring and rules, not geometry.
"""

from __future__ import annotations

import hashlib
from typing import Any

from common.errors import CADError, ErrorCode
from engineering.drawing_engine import (
    DrawingModel,
    PlannedDimension,
    auto_scale,
    x_levels,
    drawing_checks,
    dxf_checks,
    dxf_omissions,
    export_checks,
    overall_status,
    plan_dimensions,
    render_dxf,
    render_pdf,
    render_svg,
)
from engineering.drawing_engine.plan import VIEW_AXES
from engineering.drawing_engine.synth import _dimension, hidden_edges, view_edges
from engineering.drawing_engine.models import DimensionModel, ViewModel

LINEAR_TOL_MM = 0.01


def _pass(check_id: str) -> dict[str, Any]:
    return {
        "id": check_id,
        "type": "mock",
        "expected": True,
        "measured": True,
        "tolerance": None,
        "unit": "",
        "status": "pass",
        "message": "",
    }


def _size(insp: dict[str, Any]) -> dict[str, float]:
    box = (insp.get("body") or {}).get("bounding_box_mm")
    if not box:
        raise CADError(
            ErrorCode.INVALID_OPERATION, "The scripted inspection has no bounding box."
        )
    return {a: float(box["max"][i]) - float(box["min"][i]) for i, a in enumerate("xyz")}


def _fail(report_checks: list[dict[str, Any]], message: str) -> CADError:
    return CADError(
        ErrorCode.GEOMETRY_VALIDATION_FAILED,
        message,
        details={"validation": {"status": "fail", "checks": report_checks}},
    )


def inspect_shape(insp: dict[str, Any] | None) -> dict[str, Any]:
    """Simulated ``inspect_shape``: the body block of the scripted inspection, same refusals as FreeCAD."""
    body = (insp or {}).get("body") or {}
    count = int(body.get("solid_count", 1 if body.get("bounding_box_mm") else 0))
    if count == 0:
        raise CADError(
            ErrorCode.INVALID_OPERATION,
            "The document holds no solid.",
            details={"reason": "no_solid"},
        )
    if count > 1:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The document holds more than one solid; they are not merged.",
            details={"reason": "multi_solid", "solids_found": count},
        )
    keys = ("id", "volume_mm3", "bounding_box_mm", "holes")
    return {
        "operation": "inspect_shape",
        "body": {**{k: body[k] for k in keys if k in body}, "solid_count": count},
        "validation": {
            "status": "pass",
            "checks": [_pass("solid_count"), _pass("shape_valid")],
        },
        "simulated": True,
    }


def run(
    name: str,
    params: dict[str, Any],
    state: dict[str, Any] | None,
    inspections: dict[str, dict[str, Any]],
    documents: set[str],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Run one simulated drawing operation. Returns ``(data, new_state)``; ``new_state`` is ``None`` for a read-only call."""
    if name == "create_drawing":
        src = params["source_document"]
        if src not in documents:
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND,
                f"The part document {src!r} does not exist.",
            )
        insp = inspections.get(src)
        if insp is None:
            raise CADError(
                ErrorCode.INVALID_OPERATION,
                "The mock adapter has no scripted inspection for this part.",
            )
        scale = params["scale"]
        if scale == "auto":
            size = _size(insp)
            scale = auto_scale(
                params["sheet"],
                (size["x"], size["y"], size["z"]),
                list(params["views"]),
                x_levels(insp, list(params["views"])),
            )
            if scale is None:
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS,
                    "No standard scale fits these views on the sheet.",
                )
        new = {
            "source": src,
            "sheet": params["sheet"],
            "standard": params["standard"],
            "projection": params["projection"],
            "scale": float(scale),
            "title": params.get("title") or src,
            "views": {},
            "dims": {},
            "sha": hashlib.sha256(src.encode()).hexdigest(),
        }
        return {
            "validation": {
                "status": "pass",
                "checks": [_pass("drawing_present"), _pass("source_linked")],
            },
            "drawing": {
                "sheet": new["sheet"],
                "standard": new["standard"],
                "scale": new["scale"],
                "source_document": src,
                "source_sha256": new["sha"],
            },
            "simulated": True,
        }, new
    assert state is not None
    insp = inspections[state["source"]]
    if name == "add_view":
        if params["view_id"] in state["views"]:
            raise CADError(
                ErrorCode.INVALID_OPERATION,
                f"View id {params['view_id']!r} is already used.",
            )
        new = {
            **state,
            "views": {
                **state["views"],
                params["view_id"]: {
                    "direction": params["direction"],
                    "center": (params["position"]["x"], params["position"]["y"]),
                    "show_hidden": params["show_hidden"],
                },
            },
        }
        edges, _ = view_edges(insp, params["direction"], state["scale"])
        return {
            "validation": {
                "status": "pass",
                "checks": [_pass(f"view_{params['view_id']}_visible_edges")],
            },
            "view": {
                "id": params["view_id"],
                "direction": params["direction"],
                "edge_count": len(edges),
            },
            "simulated": True,
        }, new
    if name == "add_dimension":
        view = state["views"].get(params["view_id"])
        if view is None:
            raise CADError(
                ErrorCode.NOT_FOUND,
                f"View {params['view_id']!r} is not in the drawing.",
            )
        if params["dimension_id"] in state["dims"]:
            raise CADError(
                ErrorCode.INVALID_OPERATION,
                f"Dimension id {params['dimension_id']!r} is already used.",
            )
        planned = _plan_one(insp, view["direction"], params)
        did = params["dimension_id"]
        checks = [_pass(f"dimension_value_{did}")]
        expected = params.get("expected_mm")
        if expected is not None:
            ok = abs(planned.expected_mm - expected) <= LINEAR_TOL_MM
            checks.append(
                {
                    "id": f"dimension_expected_{did}",
                    "type": "dimension",
                    "expected": expected,
                    "measured": planned.expected_mm,
                    "tolerance": LINEAR_TOL_MM,
                    "unit": "mm",
                    "status": "pass" if ok else "fail",
                    "message": ""
                    if ok
                    else f"The drawing shows {planned.expected_mm:.3f} mm but {expected:.3f} mm was expected.",
                }
            )
            if not ok:
                raise _fail(checks, "The geometry did not pass validation.")
        planned = planned.model_copy(update={"id": did, "view": params["view_id"]})
        new = {**state, "dims": {**state["dims"], did: planned.model_dump()}}
        return {
            "validation": {"status": "pass", "checks": checks},
            "dimension": {
                "id": did,
                "view": params["view_id"],
                "kind": planned.kind,
                "value_mm": planned.expected_mm,
                "source": planned.source,
            },
            "simulated": True,
        }, new
    # export_drawing (read-only)
    views = [
        ViewModel(
            id=vid,
            direction=v["direction"],
            scale=state["scale"],
            center_mm=v["center"],
            bounds=_bounds(insp, v["direction"], state["scale"]),
            edges=view_edges(insp, v["direction"], state["scale"])[0],
            hidden_edges=hidden_edges(insp, v["direction"]) if v["show_hidden"] else [],
        )
        for vid, v in state["views"].items()
    ]
    dims: list[DimensionModel] = []
    for d in state["dims"].values():
        p = PlannedDimension.model_validate(d)
        dm = _dimension(
            insp, p.model_copy(update={"view": state["views"][p.view]["direction"]})
        )
        dims.append(dm.model_copy(update={"view": p.view}))
    directions = [v["direction"] for v in state["views"].values()]
    plan = plan_dimensions(insp, directions)
    model = DrawingModel(
        title=state["title"],
        source_document=state["source"],
        source_sha256=state["sha"],
        sheet=state["sheet"],
        standard=state["standard"],
        projection=state["projection"],
        scale=state["scale"],
        views=views,
        dimensions=dims,
        skipped=plan.skipped,
    )
    # The plan's ids are the plan's, the drawing's are the caller's: compare by what each dimension measures.
    stored = [PlannedDimension.model_validate(d) for d in state["dims"].values()]
    by_key = {
        (state["views"][d.view]["direction"], d.kind, d.axis, d.hole_index): d.id
        for d in stored
    }
    planned = [
        p.model_copy(
            update={"id": by_key.get((p.view, p.kind, p.axis, p.hole_index), p.id)}
        )
        for p in plan.dimensions
    ]
    checks = drawing_checks(model, directions, planned, LINEAR_TOL_MM)
    fmt = params["format"]
    if fmt == "DXF":
        # The mock simulates TechDraw's DXF with the pure writer of the same model (simulated: true).
        payload = render_dxf(model)
        checks += dxf_checks(payload, model)
    else:
        payload = render_svg(model).encode() if fmt == "SVG" else render_pdf(model)
        checks += export_checks(fmt, payload, model)
    status = overall_status(checks)
    if status != "pass":
        raise _fail(
            checks,
            "The drawing does not match the part: "
            + ", ".join(c["id"] for c in checks if c["status"] != "pass")[:200],
        )
    return {
        "operation": "export_drawing",
        "format": fmt,
        "file": None,
        "size_bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "validation": {"status": status, "checks": checks},
        "report": {
            "geometry_only": True,
            "scale": model.scale,
            "sheet": model.sheet,
            "standard": model.standard,
            "projection": model.projection,
            "views": [
                {
                    "id": v.id,
                    "direction": v.direction,
                    "edge_count": len(v.edges),
                    "hidden_edge_count": len(v.hidden_edges),
                }
                for v in model.views
            ],
            "dimensions": [
                {
                    "id": d.id,
                    "view": d.view,
                    "kind": d.kind,
                    "value_mm": d.value_mm,
                    "source": d.source,
                    "text": d.text,
                }
                for d in model.dimensions
            ],
            "skipped": [s.model_dump() for s in model.skipped],
            **({"dxf_omitted": dxf_omissions(model)} if fmt == "DXF" else {}),
        },
        "simulated": True,
    }, None


def _bounds(
    insp: dict[str, Any], direction: str, scale: float
) -> dict[str, tuple[float, float]]:
    _, (w, h) = view_edges(insp, direction, scale)
    return {"min": (-w / 2, -h / 2), "max": (w / 2, h / 2)}


def _plan_one(
    insp: dict[str, Any], direction: str, params: dict[str, Any]
) -> PlannedDimension:
    """The dimension a caller asked for, with the value the scripted part gives."""
    kind, axis, hole = params["kind"], params.get("axis"), params.get("hole_index")
    holes = (insp.get("body") or {}).get("holes") or []
    if kind == "length":
        a, b = VIEW_AXES[direction]
        size = _size(insp)
        return PlannedDimension(
            id="",
            view=direction,
            kind="length",
            axis=axis,
            expected_mm=round(size[a if axis == "x" else b], 6),
            source="measured",
        )
    if direction != "top":
        raise CADError(
            ErrorCode.INVALID_OPERATION,
            f"Hole {hole} is not seen as a circle in the {direction} view.",
        )
    if hole is None or hole >= len(holes):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "That hole does not exist.",
            details={"holes": len(holes)},
        )
    h = holes[hole]
    box = insp["body"]["bounding_box_mm"]
    if kind == "diameter":
        return PlannedDimension(
            id="",
            view=direction,
            kind="diameter",
            axis=None,
            expected_mm=round(float(h["diameter_mm"]), 6),
            source="measured",
            hole_index=hole,
        )
    i = 0 if axis == "x" else 1
    return PlannedDimension(
        id="",
        view=direction,
        kind="position",
        axis=axis,
        expected_mm=round(float(h["center_mm"][i]) - float(box["min"][i]), 6),
        source="derived",
        hole_index=hole,
    )
