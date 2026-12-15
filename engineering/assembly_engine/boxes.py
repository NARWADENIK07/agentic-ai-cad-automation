"""Axis-aligned box math for the mock adapter (F23). Simulated geometry, not a CAD result.

A component is its source document's scripted bounding box, moved by a pose. The result is
exact only for rotations that are multiples of 90 degrees; ``exact`` says so.
"""

from __future__ import annotations

import itertools
import math
from typing import Any

Vec = tuple[float, float, float]
Box = tuple[Vec, Vec]


def rotation_matrix(rx: float, ry: float, rz: float) -> list[list[float]]:
    """Rotation about fixed X, then Y, then Z (degrees): ``Rz . Ry . Rx``."""
    a, b, c = (math.radians(v) for v in (rx, ry, rz))
    ca, sa, cb, sb, cc, sc = (
        math.cos(a),
        math.sin(a),
        math.cos(b),
        math.sin(b),
        math.cos(c),
        math.sin(c),
    )
    return [
        [cc * cb, cc * sb * sa - sc * ca, cc * sb * ca + sc * sa],
        [sc * cb, sc * sb * sa + cc * ca, sc * sb * ca - cc * sa],
        [-sb, cb * sa, cb * ca],
    ]


def apply(m: list[list[float]], v: Vec) -> Vec:
    return (
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    )


def placed_box(local: Box, position: Vec, rotation_deg: Vec) -> Box:
    """Bounding box of ``local`` rotated and moved. Corners are transformed, then re-bounded."""
    m = rotation_matrix(*rotation_deg)
    pts = [
        apply(m, (x, y, z)) for x, y, z in itertools.product(*zip(*local, strict=True))
    ]
    lo = tuple(min(p[i] for p in pts) + position[i] for i in range(3))
    hi = tuple(max(p[i] for p in pts) + position[i] for i in range(3))
    return lo, hi  # type: ignore[return-value]


def overlap(a: Box, b: Box) -> Vec:
    """Overlap length along each axis (0 when separated or only touching)."""
    return tuple(
        max(0.0, min(a[1][i], b[1][i]) - max(a[0][i], b[0][i])) for i in range(3)
    )  # type: ignore[return-value]


def volume(box: Box) -> float:
    return math.prod(box[1][i] - box[0][i] for i in range(3))


def is_right_angle(rotation_deg: Vec) -> bool:
    return all(abs(v / 90.0 - round(v / 90.0)) < 1e-9 for v in rotation_deg)


def box_of(inspection: dict[str, Any]) -> Box | None:
    """Local bounding box from a C15 inspection (``body.bounding_box_mm`` min/max), or ``None``."""
    bb = (inspection.get("body") or {}).get("bounding_box_mm")
    if not bb or "min" not in bb or "max" not in bb:
        return None
    return tuple(bb["min"]), tuple(bb["max"])  # type: ignore[return-value]
