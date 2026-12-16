"""Simulated assembly operations for ``MockAdapter`` (F23).

No CAD: a component is the scripted bounding box of its source document (``mock.inspections[doc]
["body"]["bounding_box_mm"]``, min/max) moved by a pose, and a joint puts the connector frames of
two planar box faces on top of each other. This is a test double with the same operation, error
and report shapes as the FreeCAD adapter, never evidence about real geometry.

Behavior copied from what FreeCAD 1.1.4 was measured to do (F23 spike): the solver code is 0 even
when a later joint cannot hold, and the joint's gap is what shows it. ``solver_code`` can be set to a
non-zero value to exercise the explicit solver-failure report. Only faces with opposed normals
(``fixed``, ``revolute``, ``slider`` on a box top onto a box bottom, and so on) are supported; any
other pairing is ``INVALID_OPERATION`` (``reason: mock_opposed_faces_only``).
"""

from __future__ import annotations

import copy
from typing import Any

from common.errors import CADError, ErrorCode
from engineering.assembly_engine import compute_dof
from engineering.assembly_engine import verify as verify_mod
from engineering.assembly_engine.boxes import (
    Box,
    box_of,
    is_right_angle,
    overlap,
    placed_box,
    rotation_matrix,
    volume,
)

LINEAR_TOL = 0.01
_AXIS = {"X": 0, "Y": 1, "Z": 2}
_PASS = "pass"


def _check(
    cid: str, expected: Any, measured: Any, ok: bool, message: str = ""
) -> dict[str, Any]:
    return verify_mod._check(cid, "assembly", expected, measured, 0, "", ok, message)


def empty_state() -> dict[str, Any]:
    return {"components": [], "joints": []}


def _axis_of(selector: dict[str, Any]) -> tuple[int, int]:
    n = selector["normal"]
    return _AXIS[n[1]], 1 if n[0] == "+" else -1


def _face_center(box: Box, selector: dict[str, Any]) -> tuple[list[float], list[float]]:
    """(connector origin, outward normal) of the one box face with this selector, in the component frame."""
    axis, sign = _axis_of(selector)
    lo, hi = box
    centre = [(lo[i] + hi[i]) / 2 for i in range(3)]
    centre[axis] = hi[axis] if sign > 0 else lo[axis]
    normal = [0.0, 0.0, 0.0]
    normal[axis] = float(sign)
    return centre, normal


def _comp(state: dict[str, Any], cid: str) -> dict[str, Any]:
    for c in state["components"]:
        if c["id"] == cid:
            return c
    raise CADError(
        ErrorCode.NOT_FOUND,
        f"Component {cid!r} is not in the assembly.",
        details={"component_id": cid},
    )


def _global_box(c: dict[str, Any]) -> Box | None:
    if c["box"] is None:
        return None
    return placed_box(
        tuple(map(tuple, c["box"])), tuple(c["position_mm"]), tuple(c["rotation_deg"])
    )  # type: ignore[arg-type]


def _connector(
    c: dict[str, Any], selector: dict[str, Any]
) -> tuple[list[float], list[float]]:
    if c["box"] is None:
        raise CADError(
            ErrorCode.INVALID_OPERATION,
            "The component has no solid.",
            details={"matched": 0, "component_id": c["id"]},
        )
    centre, normal = _face_center(tuple(map(tuple, c["box"])), selector)  # type: ignore[arg-type]
    m = rotation_matrix(*c["rotation_deg"])
    g = [
        sum(m[r][k] * centre[k] for k in range(3)) + c["position_mm"][r]
        for r in range(3)
    ]
    n = [sum(m[r][k] * normal[k] for k in range(3)) for r in range(3)]
    return g, n


def _report(checks: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "status": "pass" if all(c["status"] == _PASS for c in checks) else "fail",
        "checks": checks,
    }


def _joint_rows(
    state: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows, checks = [], []
    for j in state["joints"]:
        ca, cb = _comp(state, j["component_a"]), _comp(state, j["component_b"])
        pa, na = _connector(ca, j["selectors"]["a"])
        pb, nb = _connector(cb, j["selectors"]["b"])
        gap = sum((x - y) ** 2 for x, y in zip(pa, pb, strict=True)) ** 0.5
        dot = sum(x * y for x, y in zip(na, nb, strict=True))
        jc = verify_mod.joint_checks(j["id"], j["type"], gap, dot, LINEAR_TOL)
        jc.append(verify_mod.face_check(j["id"], j["type"], pa, na, pb, nb, LINEAR_TOL))
        checks.extend(jc)
        rows.append(
            {
                "id": j["id"],
                "type": j["type"],
                "component_a": j["component_a"],
                "component_b": j["component_b"],
                "selectors": j["selectors"],
                "gap_mm": round(gap, 6),
                "axis_dot": round(dot, 9),
                "satisfied": all(c["status"] == _PASS for c in jc),
            }
        )
    return rows, checks


def run(
    operation: str,
    params: dict[str, Any],
    source: dict[str, Any] | None,
    inspections: dict[str, dict[str, Any]],
    known_documents: set[str],
    solver_code: int = 0,
    volume_relative: float = 1e-4,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Run one operation. Returns ``(data, new_state)``; ``new_state`` is ``None`` for read-only operations.

    Raises:
        CADError: with the same codes the FreeCAD adapter uses.
    """
    state = copy.deepcopy(source) if source is not None else empty_state()
    if operation == "create_assembly":
        return {
            "validation": _report(
                [
                    _check("assembly_present", 1, 1, True),
                    _check("component_count", 0, 0, True),
                ]
            ),
            "assembly": "Assembly",
        }, state
    if operation == "insert_component":
        cid = params["component_id"]
        if any(c["id"] == cid for c in state["components"]):
            raise CADError(
                ErrorCode.INVALID_OPERATION,
                f"Component id {cid!r} is already used.",
                details={"component_id": cid},
            )
        if params["source_document"] not in known_documents:
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND, "The part document does not exist."
            )
        box = box_of(inspections.get(params["source_document"], {}))
        before = len(state["components"])
        state["components"].append(
            {
                "id": cid,
                "source_document": params["source_document"],
                "grounded": bool(params.get("grounded")),
                "placement_stated": False,
                "position_mm": [0.0, 0.0, 0.0],
                "rotation_deg": [0.0, 0.0, 0.0],
                "box": [list(box[0]), list(box[1])] if box else None,
                "positioned_by_joint": False,
            }
        )
        checks = [_check("component_count", before + 1, before + 1, True)]
        return {"validation": _report(checks), "component_id": cid}, state
    if operation == "place_component":
        c = _comp(state, params["component_id"])
        if (
            any(
                c["id"] in (j["component_a"], j["component_b"]) for j in state["joints"]
            )
            and not c["grounded"]
        ):
            raise CADError(
                ErrorCode.INVALID_OPERATION,
                "A component with joints is positioned by the solver; its pose cannot be set.",
                details={"component_id": c["id"]},
            )
        p, r = params["position"], params["rotation"]
        c["position_mm"], c["rotation_deg"], c["placement_stated"] = (
            [p["x"], p["y"], p["z"]],
            [r["x"], r["y"], r["z"]],
            True,
        )
        checks = [
            _check(
                f"component_placed_{c['id']}", c["position_mm"], c["position_mm"], True
            )
        ]
        if state["joints"]:
            _, jc = _joint_rows(state)
            checks.extend(jc)
        return {"validation": _report(checks), "component_id": c["id"]}, state
    if operation == "add_joint":
        return _add_joint(params, state, solver_code)
    if operation == "inspect_assembly":
        return _inspect(state, solver_code), None
    if operation == "check_interference":
        return _interference(state), None
    raise CADError(ErrorCode.UNKNOWN_OPERATION, "Operation is not registered.")


def _add_joint(
    params: dict[str, Any], state: dict[str, Any], solver_code: int
) -> tuple[dict[str, Any], dict[str, Any]]:
    jid = params["joint_id"]
    if any(j["id"] == jid for j in state["joints"]):
        raise CADError(
            ErrorCode.INVALID_OPERATION,
            f"Joint id {jid!r} is already used.",
            details={"joint_id": jid},
        )
    a, b = _comp(state, params["component_a"]), _comp(state, params["component_b"])
    pa, na = _connector(a, params["reference_a"])
    pb, nb = _connector(b, params["reference_b"])
    dot = sum(x * y for x, y in zip(na, nb, strict=True))
    if abs(dot + 1.0) > 1e-9:
        raise CADError(
            ErrorCode.INVALID_OPERATION,
            "The mock supports faces with opposed normals only.",
            details={"reason": "mock_opposed_faces_only"},
        )
    before = len(state["joints"])
    mover = next(
        (c for c in (b, a) if not c["grounded"] and not c["positioned_by_joint"]), None
    )
    if mover is not None:
        other_p = pa if mover is b else pb
        mine_p = pb if mover is b else pa
        mover["position_mm"] = [
            mover["position_mm"][i] + other_p[i] - mine_p[i] for i in range(3)
        ]
        mover["positioned_by_joint"] = True
    state["joints"].append(
        {
            "id": jid,
            "type": params["type"],
            "component_a": a["id"],
            "component_b": b["id"],
            "selectors": {"a": params["reference_a"], "b": params["reference_b"]},
        }
    )
    rows, jc = _joint_rows(state)
    checks = [
        _check("joint_count", before + 1, len(state["joints"]), True),
        _check(f"joint_references_set_{jid}", True, True, True),
        verify_mod.solver_check(solver_code),
        *jc,
    ]
    return {
        "validation": _report(checks),
        "joint_id": jid,
        "solver": {"code": solver_code},
        "joints": rows,
    }, state


def _rows(state: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for c in state["components"]:
        gb = _global_box(c)
        out.append(
            {
                "id": c["id"],
                "source_document": c["source_document"],
                "source_sha256": "",
                "source_changed": False,
                "grounded": c["grounded"],
                "placement_stated": c["placement_stated"],
                "position_mm": list(c["position_mm"]),
                "rotation_deg": list(c["rotation_deg"]),
                "has_solid": gb is not None,
                "volume_mm3": volume(gb) if gb else 0.0,
                "solid_count": 1 if gb else 0,
                "bounding_box_mm": None
                if gb is None
                else {
                    "min": list(gb[0]),
                    "max": list(gb[1]),
                    "size": [gb[1][i] - gb[0][i] for i in range(3)],
                },
            }
        )
    return out


def _inspect(state: dict[str, Any], solver_code: int) -> dict[str, Any]:
    components = _rows(state)
    joints, jc = _joint_rows(state)
    checks = [verify_mod.solver_check(solver_code), *jc]
    for row in components:
        if row["grounded"] and not row["placement_stated"]:
            checks.append(
                _check(
                    f"grounded_placed_{row['id']}",
                    True,
                    False,
                    False,
                    f"Component {row['id']!r} is grounded but no placement was ever stated.",
                )
            )
    return {
        "assembly": {
            "id": "Assembly",
            "component_count": len(components),
            "joint_count": len(joints),
        },
        "components": components,
        "joints": joints,
        "solver": {"code": solver_code, "ok": solver_code == 0},
        "degrees_of_freedom": compute_dof(components, joints),
        "validation": _report(checks),
        "simulated": True,
    }


def _interference(state: dict[str, Any]) -> dict[str, Any]:
    solids, not_checked = [], []
    for c in state["components"]:
        gb = _global_box(c)
        (solids if gb else not_checked).append(
            (c["id"], gb, c)
            if gb
            else {"id": c["id"], "reason": "the component has no solid"}
        )
    pairs, skipped = [], []
    exact = True
    for i in range(len(solids)):
        for j in range(i + 1, len(solids)):
            (na, ba, ca), (nb, bb, cb) = solids[i], solids[j]
            ov = overlap(ba, bb)
            if min(ov) <= LINEAR_TOL:
                skipped.append(
                    {"a": na, "b": nb, "reason": "bounding boxes do not overlap"}
                )
                continue
            exact = (
                exact
                and is_right_angle(tuple(ca["rotation_deg"]))
                and is_right_angle(tuple(cb["rotation_deg"]))
            )
            pairs.append(
                {
                    "a": na,
                    "b": nb,
                    "common_volume_mm3": ov[0] * ov[1] * ov[2],
                    "volume_a_mm3": volume(ba),
                    "volume_b_mm3": volume(bb),
                    "bbox_overlap_mm": [round(v, 6) for v in ov],
                }
            )
    return {
        "pairs": pairs,
        "skipped_pairs": skipped,
        "not_checked": not_checked,
        "checked_pairs": len(pairs),
        "exact": exact,
        "components": [s[0] for s in solids],
        "simulated": True,
    }
