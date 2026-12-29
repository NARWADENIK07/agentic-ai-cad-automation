"""ISO metric coarse threads: pitch and tapping drill, in mm (F38, D-090 point 2, D-092).

The bore of a threaded hole gets the tapping drill. The thread itself is data; it is not modeled.

Where the numbers come from: the thread table inside FreeCAD 1.1.4. On 2026-12-28 all 12 pitches and drills were
compared with two published tables, one of a drill manufacturer (Hartner, 2025, which names DIN 13 and DIN 336) and
one of AMESweb: no difference. The texts of ISO 261 (pitch) and ISO 2306 (tapping drill) were NOT read, so the values
are not checked against the standard. The owner released the sizes on 2026-12-29 on the condition that ``DRILL_NOTE``
stays in the user documents and in the tool descriptions.
"""

from __future__ import annotations

from typing import Literal

ThreadSize = Literal[
    "M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12", "M16", "M20", "M24"
]

DRILL_NOTE = (
    "The drill values agree with FreeCAD's table, a Hartner drill poster naming DIN 336 and AMESweb, "
    "and have not been checked against the ISO or DIN text."
)

# size: (pitch, tapping drill)
COARSE_THREADS: dict[str, tuple[float, float]] = {
    "M2": (0.4, 1.6),
    "M2.5": (0.45, 2.05),
    "M3": (0.5, 2.5),
    "M4": (0.7, 3.3),
    "M5": (0.8, 4.2),
    "M6": (1.0, 5.0),
    "M8": (1.25, 6.8),
    "M10": (1.5, 8.5),
    "M12": (1.75, 10.2),
    "M16": (2.0, 14.0),
    "M20": (2.5, 17.5),
    "M24": (3.0, 21.0),
}


def nominal_diameter(size: str) -> float:
    """Outer diameter of the thread (mm): 8 for ``M8``."""
    return float(size[1:])


__all__ = ["COARSE_THREADS", "DRILL_NOTE", "ThreadSize", "nominal_diameter"]
