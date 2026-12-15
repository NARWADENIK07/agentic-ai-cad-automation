"""Round-trip verdict computed by the app, not trusted from the CAD runtime (F22, CLAUDE.md rule 6).

The runtime reports measured numbers before and after an export; this module recomputes the
checks from those numbers with the project tolerances. A runtime that says "pass" over numbers
that do not agree is overruled. Pure Python.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MESH_VOLUME_RELATIVE = 0.005


class Facts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    size_mm: list[float] = Field(min_length=3, max_length=3)
    volume_mm3: float
    solid_count: int


class Check(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    expected: float
    measured: float
    tolerance: float
    unit: str
    status: Literal["pass", "fail"]


class RoundTripReport(BaseModel):
    """Before and after an export: bounding box size, volume, solid count, and the verdict."""

    model_config = ConfigDict(extra="forbid")

    format: str
    status: Literal["pass", "fail"]
    exact: bool
    mesh: bool
    before: Facts
    after: Facts
    checks: list[Check]


def facts_from(raw: dict[str, Any]) -> Facts:
    """Read the runtime's facts shape (``bbox_mm.size``, ``volume_mm3``, ``solid_count``)."""
    return Facts(
        size_mm=[float(v) for v in raw["bbox_mm"]["size"]],
        volume_mm3=float(raw["volume_mm3"]),
        solid_count=int(raw["solid_count"]),
    )


def compare_round_trip(
    fmt: str,
    before: Facts,
    after: Facts,
    *,
    linear_mm: float = 0.01,
    volume_relative: float = 1e-4,
    mesh: bool = False,
) -> RoundTripReport:
    """Recompute the checks. A mesh uses at least ``MESH_VOLUME_RELATIVE`` for the volume."""
    rel = max(volume_relative, MESH_VOLUME_RELATIVE) if mesh else volume_relative
    checks: list[Check] = []
    for axis, b, a in zip("xyz", before.size_mm, after.size_mm, strict=True):
        checks.append(
            Check(
                id=f"bbox_{axis}",
                expected=b,
                measured=a,
                tolerance=linear_mm,
                unit="mm",
                status="pass" if abs(a - b) <= linear_mm else "fail",
            )
        )
    allowed = max(before.volume_mm3 * rel, 1e-6)
    checks.append(
        Check(
            id="volume",
            expected=before.volume_mm3,
            measured=after.volume_mm3,
            tolerance=allowed,
            unit="mm3",
            status="pass"
            if abs(after.volume_mm3 - before.volume_mm3) <= allowed
            else "fail",
        )
    )
    checks.append(
        Check(
            id="solid_count",
            expected=before.solid_count,
            measured=after.solid_count,
            tolerance=0,
            unit="",
            status="pass" if before.solid_count == after.solid_count else "fail",
        )
    )
    status = "pass" if all(c.status == "pass" for c in checks) else "fail"
    return RoundTripReport(
        format=fmt,
        status=status,
        exact=not mesh,
        mesh=mesh,
        before=before,
        after=after,
        checks=checks,
    )


def report_from_runtime(
    raw: dict[str, Any], *, linear_mm: float = 0.01, volume_relative: float = 1e-4
) -> RoundTripReport:
    """Build the verdict from a runtime ``round_trip`` dict, recomputing every check."""
    return compare_round_trip(
        str(raw["format"]),
        facts_from(raw["before"]),
        facts_from(raw["after"]),
        linear_mm=linear_mm,
        volume_relative=volume_relative,
        mesh=bool(raw.get("mesh")),
    )
