"""Interference verdict for placed solids (F23, ADR D-034).

The CAD process measures; this module decides, so the rule exists once and the mock and the
FreeCAD adapter agree. It is a **geometric check of the placed solids' overlap**, nothing more:
it is not a clearance, fit, tolerance-stack or motion check, and it never calls an assembly
acceptable. Solids that only touch have zero common volume and are not interference.

A pair interferes when its common volume exceeds
``max(volume_floor_mm3, volume_relative x smaller solid volume)``.
"""

from __future__ import annotations

from typing import Any

INTERFERENCE_LABEL = "geometric_check"
INTERFERENCE_NOTE = "Geometric overlap of the placed solids only. Not a clearance, fit, tolerance stack or motion check."


def is_interference(
    common_mm3: float,
    volume_a: float,
    volume_b: float,
    volume_relative: float,
    floor_mm3: float,
) -> bool:
    threshold = max(floor_mm3, volume_relative * min(volume_a, volume_b))
    return common_mm3 > threshold


def assess_interference(
    raw: dict[str, Any], volume_relative: float, floor_mm3: float = 1.0
) -> dict[str, Any]:
    """Turn the CAD process's raw pair measurements into the final report.

    ``raw``: ``{"pairs": [{a, b, common_volume_mm3, volume_a_mm3, volume_b_mm3, bbox_overlap_mm}],
    "skipped_pairs": [{a, b, reason}], "not_checked": [{id, reason}], "checked_pairs": int}``.
    A component in ``not_checked`` has no solid; it is listed, never counted as passing.
    """
    interfering = []
    touching_or_clear = 0
    for p in raw.get("pairs", []):
        if is_interference(
            p["common_volume_mm3"],
            p["volume_a_mm3"],
            p["volume_b_mm3"],
            volume_relative,
            floor_mm3,
        ):
            interfering.append(
                {
                    "a": p["a"],
                    "b": p["b"],
                    "common_volume_mm3": p["common_volume_mm3"],
                    "bbox_overlap_mm": p.get("bbox_overlap_mm"),
                }
            )
        else:
            touching_or_clear += 1
    return {
        INTERFERENCE_LABEL: True,
        "note": INTERFERENCE_NOTE,
        "interference_found": bool(interfering),
        "pairs": interfering,
        "checked_pairs": raw.get("checked_pairs", len(raw.get("pairs", []))),
        "clear_pairs": touching_or_clear,
        "skipped_pairs": raw.get("skipped_pairs", []),
        "not_checked": raw.get("not_checked", []),
        "tolerance": {
            "volume_relative": volume_relative,
            "volume_floor_mm3": floor_mm3,
        },
        "exact": raw.get("exact", True),
    }
