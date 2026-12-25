"""Verified requirements -> CAD-IR (F10, ADR D-021).

The model never writes CAD-IR. Every value in the IR is a verified requirement
(F09) or plain arithmetic on one (hole positions from an edge offset, radius from
a diameter). Arithmetic results are marked ``derived``. Nothing is defaulted; a
layout the code cannot place without guessing raises ``CADError``.

Units: requirements are in mm, so the IR is in mm.
"""

from __future__ import annotations

from typing import Any

from agent_core.requirements import Requirement
from cad_ir import CADIR, parse_cad_ir
from common.config import Tolerances
from common.errors import CADError, ErrorCode

EXECUTABLE_INTENTS = ("create_mounting_plate", "create_box", "create_cylinder")
_CS_PLATE = {
    "id": "cs_plate",
    "origin": "plate lower-left corner",
    "axes": "X right, Y up, Z out of plate (top face)",
    "handedness": "right",
}
_CS_PART = {
    "id": "cs_part",
    "origin": "part origin",
    "axes": "X right, Y up, Z up out of the base",
    "handedness": "right",
}


def _mm(value: float) -> dict[str, Any]:
    return {"value": round(float(value), 6), "unit": "mm"}


def needs_confirmation(req: Requirement | None) -> bool:
    """True for a value read from an attachment or drawing that no person has confirmed (F25).

    Text the user typed (``provenance == "user"``) counts as confirmed; a value extracted from an attachment
    does not until ``confirmed`` is set by an explicit confirmation.
    """
    return req is not None and req.provenance == "extracted" and not req.confirmed


def _param(
    pid: str,
    name: str,
    value: float | None,
    req: Requirement | None,
    *,
    derived: bool = False,
    unit: str = "mm",
    basis: Requirement | None = None,
) -> dict[str, Any]:
    return {
        "id": pid,
        "name": name,
        "value": None if value is None else round(float(value), 6),
        "unit": unit,
        "tolerance": None,
        "source": "derived" if derived else (req.provenance if req else "user"),
        "confirmed": value is not None
        and not needs_confirmation(req)
        and not needs_confirmation(basis),
        "critical": True,
    }


def _need(reqs: dict[str, Requirement], field: str) -> Requirement:
    if (
        field not in reqs
    ):  # find_missing guarantees this; fail loudly if called out of order
        raise CADError(
            ErrorCode.CLARIFICATION_REQUIRED,
            "A required value is missing.",
            details={"field": field},
        )
    return reqs[field]


def _num(reqs: dict[str, Requirement], field: str) -> float:
    return float(_need(reqs, field).value)  # type: ignore[arg-type]


def _unplaceable(message: str, **details: Any) -> CADError:
    return CADError(ErrorCode.INVALID_PARAMETERS, message, details=details)


def hole_positions(
    reqs: dict[str, Requirement], length: float, width: float
) -> list[tuple[float, float]]:
    """Hole centres in the plate frame (origin: lower-left corner, mm).

    Only layouts that need no guess are accepted: explicit positions, or four
    holes from an edge offset (one distance, or one per axis).
    """
    reference = str(_need(reqs, "hole_reference").value)
    count = int(_need(reqs, "hole_count").value)  # type: ignore[arg-type]
    if "hole_positions" in reqs:
        raw = [(float(x), float(y)) for x, y in reqs["hole_positions"].value]  # type: ignore[union-attr]
        if reference == "plate_center":
            raw = [(x + length / 2, y + width / 2) for x, y in raw]
        return raw  # plate_corner / plate_edges: measured from the lower-left corner
    if "hole_offset_x" in reqs and "hole_offset_y" in reqs:
        dx, dy = _num(reqs, "hole_offset_x"), _num(reqs, "hole_offset_y")
    elif "hole_edge_offset" in reqs:
        dx = dy = _num(reqs, "hole_edge_offset")
    else:
        raise CADError(
            ErrorCode.CLARIFICATION_REQUIRED,
            "Hole positions are missing.",
            details={"field": "hole_edge_offset"},
        )
    if reference == "plate_center":
        raise _unplaceable(
            "An offset from the edges cannot be measured from the plate center. Give explicit positions."
        )
    if count != 4:
        raise _unplaceable(
            "An edge offset places holes in the four corners only. For another count, give explicit positions.",
            hole_count=count,
        )
    return [(dx, dy), (length - dx, dy), (dx, width - dy), (length - dx, width - dy)]


def _check_inside(
    points: list[tuple[float, float]], length: float, width: float, diameter: float
) -> None:
    r = diameter / 2
    for k, (x, y) in enumerate(points, start=1):
        if x - r < 0 or y - r < 0 or x + r > length or y + r > width:
            raise _unplaceable(
                f"Hole {k} does not fit inside the plate.", hole=k, x_mm=x, y_mm=y
            )
    for i, a in enumerate(points):
        for b in points[i + 1 :]:
            if (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 < diameter**2:
                raise _unplaceable(
                    "Two holes overlap or share a position.", x_mm=a[0], y_mm=a[1]
                )


def _expectation(
    eid: str,
    kind: str,
    expected: float,
    unit: str,
    tol: float,
    feature: str | None = None,
    index: int | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": eid,
        "type": kind,
        "expected": round(expected, 6),
        "unit": unit,
        "tolerance": tol,
    }
    if feature:
        out["feature_id"] = feature
    if index is not None:
        out["x_index"] = index
    return out


def _plate(reqs: dict[str, Requirement], tol: float) -> dict[str, Any]:
    length, width, thick = (
        _num(reqs, f) for f in ("plate_length", "plate_width", "plate_thickness")
    )
    diameter = _num(reqs, "hole_diameter")
    points = hole_positions(reqs, length, width)
    count = int(_need(reqs, "hole_count").value)  # type: ignore[arg-type]
    if len(points) != count:
        raise _unplaceable(
            "The number of hole positions differs from the hole count.",
            positions=len(points),
            count=count,
        )
    _check_inside(points, length, width, diameter)
    parameters = [
        _param("plate_length", "Plate length", length, reqs["plate_length"]),
        _param("plate_width", "Plate width", width, reqs["plate_width"]),
        _param("plate_thickness", "Plate thickness", thick, reqs["plate_thickness"]),
        _param("hole_diameter", "Hole diameter", diameter, reqs["hole_diameter"]),
    ]
    for field, label in (
        ("hole_edge_offset", "Hole offset from the edges"),
        ("hole_offset_x", "Hole offset in X"),
        ("hole_offset_y", "Hole offset in Y"),
    ):
        if field in reqs:
            parameters.append(_param(field, label, _num(reqs, field), reqs[field]))
    expectations = [
        _expectation("exp_bbox_x", "bbox_x", length, "mm", tol),
        _expectation("exp_bbox_y", "bbox_y", width, "mm", tol),
        _expectation("exp_bbox_z", "bbox_z", thick, "mm", tol),
        _expectation("exp_solid_count", "solid_count", 1, "count", 0),
        _expectation(
            "exp_hole_count", "hole_count", len(points), "count", 0, "mount_holes"
        ),
        _expectation(
            "exp_hole_diameter", "hole_diameter", diameter, "mm", tol, "mount_holes"
        ),
    ]
    for k, (x, y) in enumerate(points, start=1):
        expectations.append(
            _expectation(
                f"exp_hole_{k}_x", "hole_center_x", x, "mm", tol, "mount_holes", k
            )
        )
        expectations.append(
            _expectation(
                f"exp_hole_{k}_y", "hole_center_y", y, "mm", tol, "mount_holes", k
            )
        )
    return {
        "name": "mounting_plate",
        "coordinate_systems": [_CS_PLATE],
        "parameters": parameters,
        "features": [
            {
                "id": "base_sketch",
                "type": "rectangle_sketch",
                "inputs": [],
                "depends_on": [],
                "coordinate_system": "cs_plate",
                "parameters": {
                    "origin": {"x": _mm(0), "y": _mm(0)},
                    "width": {"ref": "plate_length"},
                    "height": {"ref": "plate_width"},
                },
            },
            {
                "id": "base_pad",
                "type": "extrude",
                "inputs": ["base_sketch"],
                "depends_on": ["base_sketch"],
                "parameters": {"length": {"ref": "plate_thickness"}},
            },
            {
                "id": "mount_holes",
                "type": "hole_pattern",
                "inputs": [],
                "depends_on": ["base_pad"],
                "coordinate_system": "cs_plate",
                "parameters": {
                    "placement": {"face": "top"},
                    "diameter": {"ref": "hole_diameter"},
                    "positions": [{"x": _mm(x), "y": _mm(y)} for x, y in points],
                    "through_all": True,
                },
            },
        ],
        "validation_expectations": expectations,
    }


def _box(reqs: dict[str, Requirement], tol: float) -> dict[str, Any]:
    length, width, height = (_num(reqs, f) for f in ("length", "width", "height"))
    return {
        "name": "box",
        "coordinate_systems": [_CS_PART],
        "parameters": [
            _param("box_length", "Length", length, reqs["length"]),
            _param("box_width", "Width", width, reqs["width"]),
            _param("box_height", "Height", height, reqs["height"]),
        ],
        "features": [
            # Sketch and pad, like the plate: it has constraints and can be inspected independently (F57, D-068).
            {
                "id": "base_sketch",
                "type": "rectangle_sketch",
                "inputs": [],
                "depends_on": [],
                "coordinate_system": "cs_part",
                "parameters": {
                    "origin": {"x": _mm(0), "y": _mm(0)},
                    "width": {"ref": "box_length"},
                    "height": {"ref": "box_width"},
                },
            },
            {
                "id": "base_pad",
                "type": "extrude",
                "inputs": ["base_sketch"],
                "depends_on": ["base_sketch"],
                "parameters": {"length": {"ref": "box_height"}},
            },
        ],
        "validation_expectations": [
            _expectation("exp_bbox_x", "bbox_x", length, "mm", tol),
            _expectation("exp_bbox_y", "bbox_y", width, "mm", tol),
            _expectation("exp_bbox_z", "bbox_z", height, "mm", tol),
            _expectation("exp_solid_count", "solid_count", 1, "count", 0),
        ],
    }


def _cylinder(reqs: dict[str, Requirement], tol: float) -> dict[str, Any]:
    diameter, height = _num(reqs, "diameter"), _num(reqs, "height")
    return {
        "name": "cylinder",
        "coordinate_systems": [_CS_PART],
        "parameters": [
            _param("cyl_diameter", "Diameter", diameter, reqs["diameter"]),
            _param(
                "cyl_radius",
                "Radius (diameter / 2)",
                diameter / 2,
                None,
                derived=True,
                basis=reqs["diameter"],
            ),
            _param("cyl_height", "Height", height, reqs["height"]),
        ],
        "features": [
            {
                "id": "base_cylinder",
                "type": "cylinder",
                "inputs": [],
                "depends_on": [],
                "parameters": {
                    "radius": {"ref": "cyl_radius"},
                    "height": {"ref": "cyl_height"},
                },
            },
        ],
        "validation_expectations": [
            _expectation("exp_bbox_x", "bbox_x", diameter, "mm", tol),
            _expectation("exp_bbox_y", "bbox_y", diameter, "mm", tol),
            _expectation("exp_bbox_z", "bbox_z", height, "mm", tol),
            _expectation("exp_solid_count", "solid_count", 1, "count", 0),
        ],
    }


_BUILDERS = {
    "create_mounting_plate": _plate,
    "create_box": _box,
    "create_cylinder": _cylinder,
}


def build_cad_ir(
    intent: str,
    requirements: dict[str, Requirement],
    *,
    document_name: str | None = None,
    tolerances: Tolerances | None = None,
) -> CADIR:
    """Build and validate the CAD-IR for an executable intent.

    Raises:
        CADError: ``CAPABILITY_UNSUPPORTED`` for an intent the agent cannot execute yet;
            ``INVALID_PARAMETERS`` when the stated values cannot be placed (hole outside
            the plate, edge offset with a count other than four); ``CLARIFICATION_REQUIRED``
            if a required value is absent or an extracted value is unconfirmed (F25);
            ``CAD_IR_INVALID`` from the IR validator.
    """
    builder = _BUILDERS.get(intent)
    if builder is None:
        raise CADError(
            ErrorCode.CAPABILITY_UNSUPPORTED,
            "The agent cannot build this kind of request yet.",
            details={"intent": intent},
        )
    unconfirmed = sorted(f for f, r in requirements.items() if needs_confirmation(r))
    if (
        unconfirmed
    ):  # F25: nothing read from a drawing or attachment reaches a plan unconfirmed
        raise CADError(
            ErrorCode.CLARIFICATION_REQUIRED,
            "Values read from an attachment must be confirmed before a plan is built.",
            details={"unconfirmed": unconfirmed},
        )
    spec = builder(requirements, (tolerances or Tolerances()).linear_mm)
    name = spec.pop("name")
    return parse_cad_ir(
        {
            "schema_version": "0.1",
            "document": {
                "document_type": "part",
                "name": document_name or name,
                "units": "mm",
            },
            "constraints": [],
            "metadata": {"intent": intent},
            **spec,
        }
    )
