"""Independent checks of a measured assembly (C14 style, F23, ADR D-034).

The solver is not trusted on its own. FreeCAD 1.1.4 returned code 0 for an assembly whose
second fixed joint was impossible (the joint's connectors stayed 10 mm apart). So every joint is
re-measured after the solve: ``joint_checks`` compares the connector frames of the final pose.
``solver_check`` turns a non-zero solver code into an explicit failed check. Both return C14
check dicts; neither says anything about strength, fit or manufacturability.
"""

from __future__ import annotations

from typing import Any

SOLVER_FAILED = "The assembly solver reported a failure or conflict (code {code}); the poses are not reliable."
LINEAR_TOL_MM = 0.01
AXIS_TOL = 1e-6


def _check(
    check_id: str,
    kind: str,
    expected: Any,
    measured: Any,
    tol: Any,
    unit: str,
    passed: bool,
    msg: str = "",
) -> dict[str, Any]:
    return {
        "id": check_id,
        "type": kind,
        "expected": expected,
        "measured": measured,
        "tolerance": tol,
        "unit": unit,
        "status": "pass" if passed else "fail",
        "message": msg,
    }


def solver_check(code: int | None) -> dict[str, Any]:
    """``solver_ok``: passes only for code 0; ``None`` (not solved) fails with its own message."""
    if code == 0:
        return _check("solver_ok", "solver", 0, 0, 0, "", True)
    if code is None:
        return _check(
            "solver_ok", "solver", 0, None, 0, "", False, "The assembly was not solved."
        )
    return _check(
        "solver_ok", "solver", 0, code, 0, "", False, SOLVER_FAILED.format(code=code)
    )


def joint_checks(
    joint_id: str,
    joint_type: str,
    gap_mm: float,
    axis_dot: float,
    tolerance_mm: float = LINEAR_TOL_MM,
) -> list[dict[str, Any]]:
    """Checks for one joint from its measured connector gap (mm) and the dot product of the connector axes.

    ``fixed`` and ``revolute``: connector origins must coincide. ``slider``: they may differ along
    the axis, so only the axis alignment is checked. All types: the axes must be parallel (dot of
    +1 or -1 within ``AXIS_TOL``).
    """
    out: list[dict[str, Any]] = []
    aligned = abs(abs(axis_dot) - 1.0) <= AXIS_TOL
    if joint_type in ("fixed", "revolute"):
        ok = gap_mm <= tolerance_mm
        msg = (
            ""
            if ok
            else (
                f"Joint {joint_id!r} is not satisfied after solving: its connectors are {gap_mm:.3f} mm apart. "
                "The joints of this component conflict or cannot all hold."
            )
        )
        out.append(
            _check(
                f"joint_satisfied_{joint_id}",
                "joint",
                0.0,
                round(gap_mm, 6),
                tolerance_mm,
                "mm",
                ok,
                msg,
            )
        )
    msg = (
        ""
        if aligned
        else f"Joint {joint_id!r}: the connector axes are not parallel after solving."
    )
    out.append(
        _check(
            f"joint_axes_{joint_id}",
            "joint",
            1.0,
            round(abs(axis_dot), 9),
            AXIS_TOL,
            "",
            aligned,
            msg,
        )
    )
    return out
