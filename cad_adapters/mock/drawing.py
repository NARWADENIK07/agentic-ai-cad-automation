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
    detail_checks,
    detail_target,
    drawing_checks,
    dxf_checks,
    dxf_omissions,
    export_checks,
    overall_status,
    plan_dimensions,
    render_dxf,
    render_pdf,
    render_svg,
    section_checks,
    view_report,
)
from engineering.drawing_engine.plan import VIEW_AXES
from engineering.drawing_engine.synth import (
    _dimension,
    _principal,
    bore_wall,
    clip_to_circle,
    hidden_edges,
    section_fields,
    view_edges,
)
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


def _refuse(code: ErrorCode, message: str, reason: str, **details: Any) -> CADError:
    return CADError(code, message, details={"reason": reason, **details})


def _hole(insp: dict[str, Any], index: int) -> dict[str, Any]:
    holes = (insp.get("body") or {}).get("holes") or []
    if index >= len(holes):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            f"The part has {len(holes)} holes; hole_index {index} does not exist.",
            details={"holes": len(holes), "hole_index": index},
        )
    return holes[index]


def _add_section(
    insp: dict[str, Any], state: dict[str, Any], params: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Simulated ``add_section_view``: the same refusals and reasons as the FreeCAD runtime."""
    vid, label, cut = params["view_id"], params["label"], params["cut"]
    if vid in state["views"]:
        raise CADError(ErrorCode.INVALID_OPERATION, f"View id {vid!r} is already used.")
    if any(v.get("label") == label for v in state["views"].values()):
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            f"Section label {label!r} is already used.",
            "label_used",
            label=label,
        )
    base = state["views"].get(params["base_view"])
    if base is None:
        raise CADError(
            ErrorCode.NOT_FOUND, f"View {params['base_view']!r} is not in the drawing."
        )
    if "xyz"[_principal(_hole(insp, cut["hole_index"])["axis"])] == cut["axis"]:
        raise _refuse(
            ErrorCode.INVALID_PARAMETERS,
            "The cut normal must be perpendicular to the hole axis.",
            "cut_not_along_hole",
        )
    if base.get("kind") in ("section", "detail") or cut["axis"] not in VIEW_AXES.get(
        base["direction"], ()
    ):
        raise _refuse(
            ErrorCode.INVALID_PARAMETERS,
            "The base view must be a plain view that shows the cut plane edge-on.",
            "base_view_not_edge_on",
            base_view=params["base_view"],
        )
    fields = section_fields(insp, cut["hole_index"], cut["axis"], base["direction"])
    view = {
        "kind": "section",
        "direction": fields["direction"],
        "center": (params["position"]["x"], params["position"]["y"]),
        "show_hidden": False,
        "base_view": params["base_view"],
        "label": label,
        "cut": cut,
    }
    return {
        "validation": {"status": "pass", "checks": [_pass(f"view_{vid}_from_brep")]},
        "view": {
            "id": vid,
            "kind": "section",
            "direction": fields["direction"],
            "label": label,
            "base_view": params["base_view"],
            "edge_count": len(fields["edges"]),
            "cut_area_mm2": round(fields["expected_cut_area_mm2"], 6),
        },
        "simulated": True,
    }, {**state, "views": {**state["views"], vid: view}}


def _section_model(insp: dict[str, Any], state: dict[str, Any], vid: str) -> ViewModel:
    v = state["views"][vid]
    base = state["views"][v["base_view"]]
    fields = section_fields(
        insp, v["cut"]["hole_index"], v["cut"]["axis"], base["direction"]
    )
    cut = fields.pop("cut")
    return ViewModel(
        id=vid,
        kind="section",
        scale=state["scale"],
        center_mm=v["center"],
        label=v["label"],
        base_view=v["base_view"],
        cut_line={**cut, "label": v["label"]},
        **fields,
    )


def _add_detail(
    insp: dict[str, Any], state: dict[str, Any], params: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Simulated ``add_detail_view``: the same refusals and reasons as the FreeCAD runtime."""
    vid, label, views = params["view_id"], params["label"], state["views"]
    bid, k = params["base_view"], params["anchor"]["hole_index"]
    if vid in views:
        raise CADError(ErrorCode.INVALID_OPERATION, f"View id {vid!r} is already used.")
    if any(v.get("label") == label for v in views.values()):
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            f"View label {label!r} is already used.",
            "label_used",
            label=label,
        )
    base = views.get(bid)
    if base is None:
        raise CADError(ErrorCode.NOT_FOUND, f"View {bid!r} is not in the drawing.")
    if (
        base.get("kind") in ("section", "detail")
        or base["direction"] not in VIEW_AXES
        or base["direction"] == "isometric"
    ):
        raise _refuse(
            ErrorCode.INVALID_PARAMETERS,
            "The base view of a detail must be a plain view.",
            "base_view_not_plain",
            base_view=bid,
        )
    if any(v.get("kind") == "detail" and v["base_view"] == bid for v in views.values()):
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            f"View {bid!r} already has a detail circle; one per view is supported.",
            "base_view_has_detail",
            base_view=bid,
        )
    if params["ratio"] <= state["scale"]:
        raise _refuse(
            ErrorCode.INVALID_PARAMETERS,
            "The detail ratio must be larger than the sheet scale.",
            "ratio_not_larger",
        )
    hole = _hole(insp, k)
    if "xyz"[_principal(hole["axis"])] in VIEW_AXES[base["direction"]]:
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            f"Hole {k} is not seen as a circle in the {base['direction']} view.",
            "hole_not_circle_in_view",
            hole_index=k,
        )
    if params["radius_mm"] <= hole["diameter_mm"] / 2 * 1.05:
        raise _refuse(
            ErrorCode.INVALID_PARAMETERS,
            "The detail circle must be larger than the hole.",
            "radius_too_small",
        )
    view = {
        "kind": "detail",
        "direction": base["direction"],
        "center": (params["position"]["x"], params["position"]["y"]),
        "show_hidden": False,
        "base_view": bid,
        "label": label,
        "hole_index": k,
        "radius_mm": params["radius_mm"],
        "ratio": params["ratio"],
    }
    new = {**state, "views": {**views, vid: view}}
    edges = _detail_model(insp, new, vid).edges
    if not edges:  # the simulated part draws its holes only in the top view
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            f"Hole {k} does not appear as a visible circle in view {bid!r}.",
            "hole_not_visible",
            hole_index=k,
        )
    return {
        "validation": {"status": "pass", "checks": [_pass(f"view_{vid}_from_brep")]},
        "view": {
            "id": vid,
            "kind": "detail",
            "direction": view["direction"],
            "label": label,
            "base_view": bid,
            "ratio": params["ratio"],
            "edge_count": len(edges),
        },
        "simulated": True,
    }, new


def _detail_model(insp: dict[str, Any], state: dict[str, Any], vid: str) -> ViewModel:
    v = state["views"][vid]
    r = v["radius_mm"]
    center = detail_target(insp, v["hole_index"], v["direction"]).center
    edges = view_edges(insp, v["direction"], state["scale"])[0]
    return ViewModel(
        id=vid,
        kind="detail",
        direction=v["direction"],
        scale=v["ratio"],
        center_mm=v["center"],
        label=v["label"],
        bounds={"min": (-r, -r), "max": (r, r)},
        edges=clip_to_circle(edges, center, r),
    )


def _circle_on(
    insp: dict[str, Any], state: dict[str, Any], vid: str
) -> dict[str, Any] | None:
    """The detail circle that base view ``vid`` carries, if a detail was made from it."""
    for v in state["views"].values():
        if v.get("kind") == "detail" and v["base_view"] == vid:
            target = detail_target(insp, v["hole_index"], v["direction"])
            return {
                "center": target.center,
                **{key: v[key] for key in ("radius_mm", "label", "ratio")},
            }
    return None


def _plan_depth(
    insp: dict[str, Any], view: dict[str, Any], params: dict[str, Any]
) -> PlannedDimension:
    """The bore length of a hole that the section cuts through its axis."""
    k = params["hole_index"]
    hole, cut = _hole(insp, k), view["cut"]
    n = "xyz".index(cut["axis"])
    plane = _hole(insp, cut["hole_index"])["center_mm"][n]
    if _principal(hole["axis"]) == n or abs(hole["center_mm"][n] - plane) > 1e-3:
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            f"Hole {k} is not cut through its axis in this view.",
            "hole_not_in_section",
            hole_index=k,
        )
    return PlannedDimension(
        id=params["dimension_id"],
        view=params["view_id"],
        kind="depth",
        axis=bore_wall(insp, k, cut["axis"])[0],
        expected_mm=float(hole["depth_mm"]),
        source="measured",
        hole_index=k,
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
    if name == "add_section_view":
        return _add_section(insp, state, params)
    if name == "add_detail_view":
        return _add_detail(insp, state, params)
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
        section = view.get("kind") == "section"
        if view.get("kind") == "detail" or section != (params["kind"] == "depth"):
            raise _refuse(
                ErrorCode.INVALID_OPERATION,
                "A depth is dimensioned on a section view, a section view takes only depths, and a "
                "detail view takes no dimensions.",
                "kind_not_on_this_view",
                view_id=params["view_id"],
            )
        planned = (
            _plan_depth(insp, view, params)
            if section
            else _plan_one(insp, view["direction"], params)
        )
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
        _section_model(insp, state, vid)
        if v.get("kind") == "section"
        else _detail_model(insp, state, vid)
        if v.get("kind") == "detail"
        else ViewModel(
            id=vid,
            direction=v["direction"],
            scale=state["scale"],
            center_mm=v["center"],
            bounds=_bounds(insp, v["direction"], state["scale"]),
            edges=view_edges(insp, v["direction"], state["scale"])[0],
            hidden_edges=hidden_edges(insp, v["direction"]) if v["show_hidden"] else [],
            detail_circle=_circle_on(insp, state, vid),
        )
        for vid, v in state["views"].items()
    ]
    dims: list[DimensionModel] = []
    for d in state["dims"].values():
        p = PlannedDimension.model_validate(d)
        if p.kind == "depth":
            cut_axis = state["views"][p.view]["cut"]["axis"]
            _, p1, p2 = bore_wall(insp, p.hole_index or 0, cut_axis)
            dims.append(
                DimensionModel(
                    id=p.id,
                    view=p.view,
                    kind="depth",
                    axis=p.axis,
                    value_mm=p.expected_mm,
                    source="measured",
                    p1=p1,
                    p2=p2,
                )  # fmt: skip
            )
            continue
        dm = _dimension(
            insp, p.model_copy(update={"view": state["views"][p.view]["direction"]})
        )
        dims.append(dm.model_copy(update={"view": p.view}))
    directions = [
        v["direction"]
        for v in state["views"].values()
        if v.get("kind") not in ("section", "detail")
    ]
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
    ] + [p for p in stored if p.kind == "depth"]
    expected_views = [v["direction"] for v in state["views"].values()]
    checks = drawing_checks(model, expected_views, planned, LINEAR_TOL_MM)
    fmt = params["format"]
    if fmt == "DXF":
        # The mock simulates TechDraw's DXF with the pure writer of the same model (simulated: true).
        payload = render_dxf(model)
        checks += dxf_checks(payload, model)
    else:
        payload = render_svg(model).encode() if fmt == "SVG" else render_pdf(model)
        checks += export_checks(fmt, payload, model)
    svg = render_svg(model).encode()
    targets = {
        vid: detail_target(insp, v["hole_index"], v["direction"])
        for vid, v in state["views"].items()
        if v.get("kind") == "detail"
    }
    checks += section_checks(svg, model) + detail_checks(svg, model, targets)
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
            "views": [view_report(v) for v in model.views],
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
