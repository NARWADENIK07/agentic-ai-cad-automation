"""The feature types CAD-IR knows (v0.1, and v0.3 at the end), and which parameters each needs.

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

# CAD-IR 0.3 (F38, D-091): every 0.1 type, some with new keys, and the types below.
_PLACE = "plane plane_offset on"
FEATURE_SPECS_03: dict[str, FeatureSpec] = {
    **FEATURE_SPECS,
    "rectangle_sketch": _spec("origin width height", _PLACE),
    "circle_sketch": _spec("center radius", _PLACE),
    "sketch": _spec("geometry", f"constraints {_PLACE}"),
    "datum_plane": _spec("offset", "tilt", (("plane", "on"),)),
    "extrude": _spec("", "reversed midplane", (("length", "up_to"),)),
    "pocket": _spec("", "reversed midplane", (("length", "through_all", "up_to"),)),
    "revolve": _spec("axis angle", "reversed"),
    "groove": _spec("axis angle", "reversed"),
    "linear_pattern": _spec("features directions"),
    "polar_pattern": _spec("features angle count", "reversed", (("axis", "axis_of"),)),
    "mirror": _spec("features plane"),
    "boss": _spec("on diameter height positions"),
    "shell": _spec("open_faces thickness direction"),
    "hole": _spec(
        "placement positions",
        "counterbore countersink reversed",
        (("diameter", "thread"), ("depth", "through_all")),
    ),
}
SKETCH_TYPES_03 = SKETCH_TYPES | {"sketch"}
PATTERN_TYPES = frozenset({"linear_pattern", "polar_pattern", "mirror"})
SOLID_TYPES_03 = (
    SOLID_TYPES | PATTERN_TYPES | {"revolve", "groove", "boss", "hole", "shell"}
)
# These use one sketch as their profile; the first two can start a part.
FIRST_SOLID_TYPES = frozenset({"extrude", "revolve"})
PROFILE_TYPES = frozenset({"extrude", "revolve", "pocket", "groove"})
