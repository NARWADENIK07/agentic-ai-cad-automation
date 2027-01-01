"""Compare what the plan expects with what an inspection measured (F10).

The check is code over measured numbers. Nothing here asks a model, and nothing
here reads the plan's own numbers back as "measured": a value that could not be
measured is ``unmeasured``, which is never reported as a pass. Units: mm, counts.
Output follows the C14 shape (``status`` and ``checks``) with one extra status,
``unmeasured``, that lowers the overall status to ``warn``.

F39 adds what a whole part needs: groups of holes (one diameter along one axis, each with its place and depth), the
number of all holes, and the volume. What the plan could not work out has no expected value and is ``unmeasured`` too.
"""

from __future__ import annotations

from typing import Any

import math

from agent_core.planning.plan import PlanExpectation, PlanHole

_AXES = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
NOT_WORKED_OUT = "This could not be worked out from the request, so it is not checked."


def measurements_from(data: dict[str, Any] | None) -> dict[str, Any]:
    """Normalise an ``inspect_document`` result, or a primitive operation result, to measurements.

    Keys present only when measured: ``bbox_x/y/z``, ``solid_count``, ``hole_count``,
    ``hole_diameters`` (list), ``hole_centers`` (list of ``(x, y)``). F39, from an inspection only: ``volume_mm3`` and
    ``bores`` (list of diameter, axis, lower end and depth), the latter only when every hole has all four.
    """
    out: dict[str, Any] = {}
    if not data:
        return out
    body = data.get("body")
    if isinstance(body, dict):
        box = body.get("bounding_box_mm")
        if isinstance(box, dict) and "size" in box:
            out.update(
                zip(
                    ("bbox_x", "bbox_y", "bbox_z"),
                    (float(v) for v in box["size"]),
                    strict=True,
                )
            )
            if (
                "min" in box and "max" in box
            ):  # kept for rule packs (F26): the plate frame is not assumed
                out["bbox_min_mm"] = tuple(float(v) for v in box["min"])
                out["bbox_max_mm"] = tuple(float(v) for v in box["max"])
        if "solid_count" in body:
            out["solid_count"] = int(body["solid_count"])
        if isinstance(body.get("volume_mm3"), int | float):
            out["volume_mm3"] = float(body["volume_mm3"])
        holes = body.get("holes")
        if isinstance(holes, list):
            out["hole_count"] = len(holes)
            out["hole_diameters"] = [float(h["diameter_mm"]) for h in holes]
            out["hole_centers"] = [
                (float(h["center_mm"][0]), float(h["center_mm"][1])) for h in holes
            ]
            if all(
                isinstance(h.get("axis"), list | tuple) and len(h["axis"]) == 3
                for h in holes
            ):
                out["hole_axes"] = [tuple(float(v) for v in h["axis"]) for h in holes]
                if all(
                    isinstance(h.get("depth_mm"), int | float)
                    and len(h["center_mm"]) == 3
                    for h in holes
                ):
                    out["bores"] = [
                        {
                            "diameter": float(h["diameter_mm"]),
                            "axis": tuple(float(v) for v in h["axis"]),
                            "at": tuple(float(v) for v in h["center_mm"]),
                            "depth": float(h["depth_mm"]),
                        }
                        for h in holes
                    ]
    geometry = data.get("geometry")
    if isinstance(geometry, dict):  # primitive result (box, cylinder)
        box = geometry.get("bounding_box_mm")
        if isinstance(box, dict) and {"x", "y", "z"} <= set(box):
            out.update(
                bbox_x=float(box["x"]), bbox_y=float(box["y"]), bbox_z=float(box["z"])
            )
        if "solid_count" in geometry:
            out["solid_count"] = int(geometry["solid_count"])
    return out


def _check(
    cid: str,
    kind: str,
    expected: float | None,
    measured: float | None,
    tol: float,
    unit: str | None,
    message: str = "",
) -> dict[str, Any]:
    if measured is None:
        status, text = "unmeasured", message or "Not measured by this adapter."
    else:
        ok = expected is not None and abs(measured - expected) <= tol
        status, text = ("pass" if ok else "fail"), message
    return {
        "id": cid,
        "type": kind,
        "expected": expected,
        "measured": measured,
        "tolerance": tol,
        "unit": unit,
        "status": status,
        "message": text,
    }


def _one_hole(cid: str, hole: PlanHole, free: list[dict[str, Any]], tol: float) -> list[dict[str, Any]]:  # fmt: skip
    """Place and depth of the nearest hole of this size and direction that no other expected hole has taken."""
    at, depth = list(hole.at), f"{cid}_depth"
    place = {"id": f"{cid}_place", "type": "hole_place", "expected": at, "tolerance": tol, "unit": "mm"}  # fmt: skip
    if not free:
        missing = "No hole of this size and direction was found here."
        return [{**place, "measured": None, "status": "fail", "message": missing}]
    best = min(free, key=lambda b: math.dist(b["at"], hole.at))
    free.remove(best)
    ok = all(abs(p - q) <= tol for p, q in zip(best["at"], hole.at, strict=True))
    return [
        {**place, "measured": list(best["at"]), "status": "pass" if ok else "fail", "message": ""},
        _check(depth, "hole_depth", hole.depth, best["depth"], tol, "mm"),
    ]  # fmt: skip


def _hole_group(e: PlanExpectation, measured: dict[str, Any]) -> list[dict[str, Any]]:
    """The holes of one diameter along one axis: how many, where, how deep."""
    tol = e.tolerance or 0.0
    if e.expected is None or e.axis is None or not e.holes:
        return [_check(e.id, e.type, e.expected, None, tol, e.unit, NOT_WORKED_OUT)]
    want, bores = _AXES[e.axis], measured.get("bores")
    count = f"{e.id}_count"
    if bores is None:
        ids = [f"{e.id}_{i}_{end}" for i in range(1, len(e.holes) + 1) for end in ("place", "depth")]  # fmt: skip
        return [
            _check(count, "hole_count", float(len(e.holes)), None, 0.0, None),
            *[_check(i, f"hole_{i.rsplit('_', 1)[1]}", None, None, tol, "mm") for i in ids],
        ]  # fmt: skip
    free = [
        b for b in bores if abs(b["diameter"] - e.expected) <= tol and math.dist(b["axis"], want) <= 1e-6
    ]  # fmt: skip
    size = f"Holes of diameter {e.expected:g} mm along {e.axis}."
    out = [_check(count, "hole_count", float(len(e.holes)), float(len(free)), 0.0, None, size)]  # fmt: skip
    for i, hole in enumerate(e.holes, 1):
        out += _one_hole(f"{e.id}_{i}", hole, free, tol)
    return out


_PART_TYPES = {
    "volume": "volume_mm3",
    "hole_total": "hole_count",
    "outer_size": "",
}  # F39


def check_expectations(
    expectations: list[PlanExpectation], measured: dict[str, Any]
) -> dict[str, Any]:
    """Return ``{"status": pass|warn|fail, "checks": [...]}``."""
    checks: list[dict[str, Any]] = []
    centers: list[tuple[float, float]] = list(measured.get("hole_centers") or [])
    wanted: dict[int, dict[str, float]] = {}
    for e in expectations:
        tol = e.tolerance or 0.0
        if e.type in ("bbox_x", "bbox_y", "bbox_z", "solid_count", "hole_count"):
            checks.append(
                _check(e.id, e.type, e.expected, measured.get(e.type), tol, e.unit)
            )
        elif e.type == "hole_diameter":
            diameters: list[float] | None = measured.get("hole_diameters")
            worst = (
                None
                if diameters is None or not diameters
                else max(diameters, key=lambda d: abs(d - (e.expected or 0)))
            )
            checks.append(
                _check(
                    e.id,
                    e.type,
                    e.expected,
                    worst,
                    tol,
                    e.unit,
                    "No holes were measured." if diameters == [] else "",
                )
            )
        elif e.type in ("hole_center_x", "hole_center_y") and e.index is not None:
            wanted.setdefault(e.index, {})["x" if e.type.endswith("x") else "y"] = (
                float(e.expected or 0.0)
            )
        elif e.type == "hole_group":
            checks += _hole_group(e, measured)
        elif e.type in _PART_TYPES:
            known = e.expected is not None
            value = measured.get(_PART_TYPES[e.type]) if known else None
            why = "" if known else NOT_WORKED_OUT
            checks.append(_check(e.id, e.type, e.expected, value, tol, e.unit, why))
        else:
            checks.append(
                _check(
                    e.id,
                    e.type,
                    e.expected,
                    None,
                    tol,
                    e.unit,
                    "No measurement exists for this check.",
                )
            )
    # Pair each expected hole centre with the nearest unused measured centre.
    tol_xy = next(
        (e.tolerance or 0.0 for e in expectations if e.type.startswith("hole_center")),
        0.0,
    )
    free = list(centers)
    for k in sorted(wanted):
        ex, ey = wanted[k]["x"], wanted[k]["y"]
        if "hole_centers" not in measured:
            checks.append(
                _check(f"hole_{k}_center", "hole_center", None, None, tol_xy, "mm")
            )
            continue
        if not free:
            checks.append(
                {
                    "id": f"hole_{k}_center",
                    "type": "hole_center",
                    "expected": [ex, ey],
                    "measured": None,
                    "tolerance": tol_xy,
                    "unit": "mm",
                    "status": "fail",
                    "message": "No hole was found here.",
                }
            )
            continue
        best = min(free, key=lambda c: (c[0] - ex) ** 2 + (c[1] - ey) ** 2)
        free.remove(best)
        ok = abs(best[0] - ex) <= tol_xy and abs(best[1] - ey) <= tol_xy
        checks.append(
            {
                "id": f"hole_{k}_center",
                "type": "hole_center",
                "expected": [ex, ey],
                "measured": [best[0], best[1]],
                "tolerance": tol_xy,
                "unit": "mm",
                "status": "pass" if ok else "fail",
                "message": "",
            }
        )
    statuses = {c["status"] for c in checks}
    status = (
        "fail"
        if "fail" in statuses
        else "warn"
        if ("unmeasured" in statuses or not checks)
        else "pass"
    )
    return {"status": status, "checks": checks}
