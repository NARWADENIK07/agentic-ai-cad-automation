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
    build_title_block,
    center_mark_checks,
    detail_checks,
    detail_target,
    drawing_checks,
    dxf_center_mark_omissions,
    dxf_solid_hidden_edges,
    dxf_view_graphics_omissions,
    dxf_checks,
    callout_checks,
    arrangement_checks,
    dxf_omits_projection,
    export_refusal,
    hidden_hole_checks,
    label_checks,
    hole_skip_warning,
    hole_skips,
    scale_label,
    sheet_checks,
    unfilled_fields,
    vector_checks,
    dxf_omissions,
    export_checks,
    overall_status,
    plan_like,
    render_dxf,
    render_pdf,
    render_svg,
    section_checks,
    view_report,
)
from engineering.drawing_engine.plan import VIEW_AXES, same_circle, within_hole_limit
from engineering.drawing_engine.synth import (
    _dimension,
    _principal,
    bore_wall,
    clip_to_circle,
    hidden_edges,
    section_fields,
    view_edges,
)
from engineering.drawing_engine.layout import view_point
from engineering.drawing_engine.models import (
    CAPTION_MM,
    HOLE_LIMIT_NOT_STORED,
    LAYOUT_RULES_NOT_STORED,
    DimensionModel,
    SkippedItem,
    ViewModel,
    usable_rect,
)
from engineering.drawing_engine.proposals import hidden_from
from engineering.drawing_engine.titleblock import MAX_NOTES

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
    if not edges or hidden_from(hole, base["direction"]):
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


def _recognized(insp: dict[str, Any]) -> list[dict[str, Any]]:
    """The recognizer's holes: scripted under ``recognized``, else the body's own hole list."""
    if "recognized" in insp:
        return [f for f in insp["recognized"]["features"] if f["type"] == "hole"]
    return list(insp["body"].get("holes") or [])


def _center_marks(
    insp: dict[str, Any], vid: str, v: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[SkippedItem]]:
    """Simulated ``_marks_of_view``. The simulated part shows its holes only in the top view."""
    if v["direction"] != "top":
        return [], []
    box = insp["body"]["bounding_box_mm"]
    mid = [(a + b) / 2 for a, b in zip(box["min"], box["max"])]
    marks, skipped = [], []
    for k, hole in enumerate(insp["body"].get("holes") or []):
        if _principal(hole["axis"]) != 2 or hidden_from(hole, "top"):
            continue
        c = hole["center_mm"]
        if any(
            same_circle(hole, insp["body"]["holes"][m["hole_index"]]) for m in marks
        ):
            continue  # another bore on the same axis: one circle, one mark (D-089)
        if any(
            abs(h["diameter_mm"] - hole["diameter_mm"]) <= 0.01
            and max(abs(h["center_mm"][i] - c[i]) for i in (0, 1)) <= 0.01
            for h in _recognized(insp)
        ):
            at = view_point("top", [p - m for p, m in zip(c, mid)])
            marks.append(
                {"center": at, "radius_mm": hole["diameter_mm"] / 2, "hole_index": k}
            )
        else:
            skipped.append(
                SkippedItem(
                    id=f"{vid}_hole_{k}_center_mark",
                    reason="no center mark: the feature recognizer does not confirm this hole "
                    "(for example a counterbore)",
                )
            )
    return marks, skipped


def _require_notes_clear(
    insp: dict[str, Any], state: dict[str, Any], count: int
) -> None:
    """Refuse when a view, with its caption, reaches into the strip kept for ``count`` notes."""
    if not count:
        return
    floor = usable_rect(state["sheet"], count)[3]
    blocked = [
        vid
        for vid in state["views"]
        if _view_model(insp, state, vid).sheet_bounds().max[1] + CAPTION_MM
        > floor + 0.001  # the layout rounds centers to 0.001 mm
    ]
    if blocked:
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            "The notes need the top of the sheet; move these views down: "
            + ", ".join(blocked),
            "note_overlaps_view",
            views=blocked,
        )


def _annotate(
    insp: dict[str, Any], state: dict[str, Any], params: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Simulated ``add_annotation``: the same refusals and reasons as the FreeCAD runtime."""
    passed = {"status": "pass", "checks": [_pass("recompute_ok")]}
    if params["kind"] == "note":
        notes = [*state["notes"], params["text"]]
        if len(notes) > MAX_NOTES:
            raise _refuse(
                ErrorCode.INVALID_OPERATION,
                f"A drawing has at most {MAX_NOTES} notes.",
                "too_many_notes",
            )
        _require_notes_clear(insp, state, len(notes))
        return {
            "validation": passed,
            "annotation": {
                "kind": "note",
                "number": len(notes),
                "text": params["text"],
            },
            "simulated": True,
        }, {**state, "notes": notes}
    vid = params["view_id"]
    v = state["views"].get(vid)
    if v is None:
        raise CADError(ErrorCode.NOT_FOUND, f"View {vid!r} is not in the drawing.")
    if v.get("kind") in ("section", "detail") or v["direction"] == "isometric":
        raise _refuse(
            ErrorCode.INVALID_PARAMETERS,
            "Center marks go on a plain view.",
            "view_not_plain",
        )
    if v.get("center_marks"):
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            f"View {vid!r} already has center marks.",
            "already_marked",
        )
    marks, skipped = _center_marks(insp, vid, v)
    if not marks:
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            f"View {vid!r} shows no hole that can be marked.",
            "no_holes_to_mark",
        )
    new = {**state, "views": {**state["views"], vid: {**v, "center_marks": True}}}
    return {
        "validation": passed,
        "annotation": {
            "kind": "center_marks",
            "view": vid,
            "holes": [m["hole_index"] for m in marks],
            "skipped": [s.model_dump() for s in skipped],
        },
        "simulated": True,
    }, new


def _view_model(insp: dict[str, Any], state: dict[str, Any], vid: str) -> ViewModel:
    v = state["views"][vid]
    if v.get("kind") == "section":
        return _section_model(insp, state, vid)
    if v.get("kind") == "detail":
        return _detail_model(insp, state, vid)
    return ViewModel(
        id=vid,
        direction=v["direction"],
        scale=state["scale"],
        center_mm=v["center"],
        bounds=_bounds(insp, v["direction"], state["scale"]),
        edges=view_edges(insp, v["direction"], state["scale"])[0],
        hidden_edges=hidden_edges(insp, v["direction"]) if v["show_hidden"] else [],
        detail_circle=_circle_on(insp, state, vid),
        center_marks=_center_marks(insp, vid, v)[0] if v.get("center_marks") else [],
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
    keys = ("id", "volume_mm3", "bounding_box_mm", "holes", "holes_truncated")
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
                projection=params["projection"],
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
            "hole_limit": params.get("hole_limit") or HOLE_LIMIT_NOT_STORED,
            "layout_rules": params.get("layout_rules") or LAYOUT_RULES_NOT_STORED,
            "views": {},
            "dims": {},
            "notes": [],
            "title_fields": None,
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
        _require_notes_clear(insp, new, len(state["notes"]))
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
        data, new = _add_section(insp, state, params)
        _require_notes_clear(insp, new, len(state["notes"]))
        return data, new
    if name == "add_detail_view":
        data, new = _add_detail(insp, state, params)
        _require_notes_clear(insp, new, len(state["notes"]))
        return data, new
    if name == "add_annotation":
        return _annotate(insp, state, params)
    if name == "set_title_block":
        return {
            "validation": {"status": "pass", "checks": [_pass("titleblock_fields")]},
            "title_block": {"fields": sorted(params["fields"])},
            "simulated": True,
        }, {**state, "title_fields": params["fields"]}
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
            else (_plan_group if params.get("hole_indexes") else _plan_one)(
                insp, view["direction"], params
            )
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
                **(
                    {"hole_indexes": planned.hole_indexes, "count": planned.count}
                    if planned.hole_indexes
                    else {}
                ),
            },
            "simulated": True,
        }, new
    # export_drawing (read-only)
    marked = [vid for vid, v in state["views"].items() if v.get("center_marks")]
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
        group = (
            {"hole_indexes": p.hole_indexes, "count": p.count} if p.hole_indexes else {}
        )
        dims.append(dm.model_copy(update={"view": p.view, **group}))
    directions = [
        v["direction"]
        for v in state["views"].values()
        if v.get("kind") not in ("section", "detail")
    ]
    grouped = any(d.hole_indexes for d in dims)
    limit = state["hole_limit"]
    insp = within_hole_limit(insp, limit)
    plan = plan_like(insp, directions, grouped=grouped, limit=limit)
    model = DrawingModel(
        title=state["title"],
        source_document=state["source"],
        source_sha256=state["sha"],
        sheet=state["sheet"],
        standard=state["standard"],
        projection=state["projection"],
        projection_stated=True,
        hole_limit=limit,
        layout_rules=state["layout_rules"],
        scale=state["scale"],
        views=[_view_model(insp, state, vid) for vid in state["views"]],
        dimensions=dims,
        skipped=[
            *plan.skipped,
            *(
                s
                for vid in marked
                for s in _center_marks(insp, vid, state["views"][vid])[1]
            ),
        ],
        notes=state["notes"],
    )
    if state["title_fields"]:
        fields = state["title_fields"]
        model.title_block = build_title_block(
            {**fields, "source_part": state["source"], "source_sha256": state["sha"]},
            projection=model.projection,
            standard=model.standard,
            scale_label=scale_label(model.scale),
            **{
                k: fields[k]
                for k in ("general_tolerance", "material", "approved_by")
                if k in fields
            },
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
    checks += center_mark_checks(svg, model, marked, insp, _recognized(insp))
    checks += callout_checks(svg, model, insp)
    checks += hidden_hole_checks(svg, model, insp)
    if fmt != "DXF":  # TechDraw places the text of the DXF itself
        checks += label_checks(svg, model)
    if model.title_block:
        checks += sheet_checks(model)
        if fmt == "PDF":
            checks += vector_checks(payload)
    elif model.projection_stated:
        checks += arrangement_checks(model)
    status = overall_status(checks)
    if status == "fail":
        raise _fail(checks, export_refusal(checks))
    return (
        {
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
                        "text": d.text_for(model.standard),
                        **(
                            {"hole_indexes": d.hole_indexes, "count": d.count}
                            if d.hole_indexes
                            else {}
                        ),
                    }
                    for d in model.dimensions
                ],
                "skipped": [s.model_dump() for s in model.skipped],
                **(
                    {
                        "dxf_omitted": dxf_omissions(model),
                        "dxf_title_block": False,
                        "dxf_omitted_view_graphics": dxf_view_graphics_omissions(model),
                    }
                    if fmt == "DXF"
                    else {}
                ),
                **(
                    {"dxf_solid_hidden_edges": dxf_solid_hidden_edges(model)}
                    if fmt == "DXF" and dxf_solid_hidden_edges(model)
                    else {}
                ),
                **(
                    {"dxf_projection": False}
                    if fmt == "DXF" and dxf_omits_projection(model)
                    else {}
                ),
                **(
                    {"dxf_omitted_center_marks": dxf_center_mark_omissions(model)}
                    if fmt == "DXF" and marked
                    else {}
                ),
                **(
                    {"titleblock_unfilled": unfilled_fields(model.title_block)}
                    if model.title_block
                    else {}
                ),
            },
            **({"hole_warning": hole_skip_warning(model)} if hole_skips(model) else {}),
            "simulated": True,
            "payload": payload,  # taken out by the adapter; written only when it writes files
        },
        None,
    )


def _bounds(
    insp: dict[str, Any], direction: str, scale: float
) -> dict[str, tuple[float, float]]:
    _, (w, h) = view_edges(insp, direction, scale)
    return {"min": (-w / 2, -h / 2), "max": (w / 2, h / 2)}


def _plan_group(
    insp: dict[str, Any], direction: str, params: dict[str, Any]
) -> PlannedDimension:
    """A grouped dimension (D-056): every hole is looked up, and one that differs from the first is refused."""
    group = params["hole_indexes"]
    one = {**params, "hole_indexes": None}
    found = [_plan_one(insp, direction, {**one, "hole_index": k}) for k in group]
    depths = [float(_hole(insp, k)["depth_mm"]) for k in group]
    for k, p, depth in zip(group, found, depths, strict=True):
        pairs = {"value": (p.expected_mm, found[0].expected_mm)}
        if p.kind == "diameter":
            pairs = {"diameter": pairs["value"], "depth": (depth, depths[0])}
        for what, (value, first) in pairs.items():
            if abs(value - first) > LINEAR_TOL_MM:
                raise _refuse(
                    ErrorCode.INVALID_OPERATION,
                    f"Hole {k} does not belong to this dimension: {what} is {value:.3f} mm, the first hole has "
                    f"{first:.3f} mm.",
                    "holes_differ",
                    hole_index=k,
                )
    return found[0].model_copy(update={"hole_indexes": group, "count": len(group)})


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
    if hidden_from(h, "top"):
        raise _refuse(
            ErrorCode.INVALID_OPERATION,
            f"Hole {hole} does not appear as a visible circle in the top view.",
            "hole_not_visible",
            hole_index=hole,
        )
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
