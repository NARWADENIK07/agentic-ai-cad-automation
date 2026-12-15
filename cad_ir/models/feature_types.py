"""The feature types CAD-IR v0.1 knows, and which parameters each needs.

``required`` keys that are absent or null block the feature. Each ``one_of`` group
needs exactly one member. Unknown keys are rejected so a typo cannot hide a value.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FeatureSpec:
    required: frozenset[str]
    optional: frozenset[str] = frozenset()
    one_of: tuple[tuple[str, ...], ...] = ()

    @property
    def allowed(self) -> frozenset[str]:
        return (
            self.required | self.optional | {k for group in self.one_of for k in group}
        )


def _spec(
    required: str = "", optional: str = "", one_of: tuple[tuple[str, ...], ...] = ()
) -> FeatureSpec:
    return FeatureSpec(frozenset(required.split()), frozenset(optional.split()), one_of)


FEATURE_SPECS: dict[str, FeatureSpec] = {
    "box": _spec("length width height"),
    "cylinder": _spec("radius height"),
    "rectangle_sketch": _spec("origin width height", "plane plane_offset"),
    "circle_sketch": _spec("center radius", "plane plane_offset"),
    "extrude": _spec("length", "reversed midplane"),
    "pocket": _spec("", "reversed midplane", (("length", "through_all"),)),
    "hole_pattern": _spec(
        "placement diameter positions", "reversed", (("depth", "through_all"),)
    ),
    "fillet": _spec("selector radius"),
    "chamfer": _spec("selector size"),
}
PRIMITIVE_TYPES = frozenset({"box", "cylinder"})
SKETCH_TYPES = frozenset({"rectangle_sketch", "circle_sketch"})
SOLID_TYPES = frozenset({"extrude", "pocket", "hole_pattern", "fillet", "chamfer"})
POSITION_KEYS = frozenset({"positions", "origin", "center"})
