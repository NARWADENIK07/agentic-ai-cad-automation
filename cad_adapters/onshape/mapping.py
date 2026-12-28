"""Pure mapping from validated operations (mm, degrees) to Onshape feature JSON (F28).

Provenance of each shape, checked 2026-12-15 against the public docs
(https://onshape-public.github.io/docs/api-adv/partstudios/):

* DOCUMENTED: ``BTMSketch-151`` envelope, the circle entity, the sketch-plane query by
  ``makeId("Front")``, the extrude feature (``BTMFeature-134``, ``NEW``, ``BLIND``, a
  ``BTMIndividualSketchRegionQuery-140`` on the sketch's ``featureId``, a ``depth`` expression).
* NOT SHOWN in the docs, built from the same pattern and unverified without a live run:
  the line entity (used for rectangles), the ``Top`` and ``Right`` plane ids, ``REMOVE`` as
  the extrude operation, and the unit of sketch coordinates (meters assumed).

Nothing here guesses a feature the docs never mention: fillet, chamfer, hole, revolve and
reversed or mid-plane extrudes are refused by the adapter before any request.
"""

from __future__ import annotations

from typing import Any

from common.errors import CADError, ErrorCode

PLANE_NAMES = {"XY": "Top", "XZ": "Front", "YZ": "Right"}
SKETCH_GEOMETRY = ("rectangle", "circle")


def _unsupported(message: str) -> CADError:
    return CADError(ErrorCode.CAPABILITY_UNSUPPORTED, message)


def meters(mm: float) -> float:
    return mm / 1000.0


def sketch_feature(sketch_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """``BTMSketch-151`` for a normalized ``create_sketch`` payload (rectangles and circles only)."""
    if params.get("on"):
        raise _unsupported("A sketch on a chosen face is not supported on Onshape.")
    if any(item.get("construction") for item in params["geometry"]):
        raise _unsupported("Construction geometry is not supported on Onshape.")
    if params.get("plane") not in PLANE_NAMES:
        raise _unsupported(
            "Only the XY, XZ and YZ origin planes are supported on Onshape."
        )
    if params.get("plane_offset", 0.0) != 0.0:
        raise _unsupported("A sketch plane offset is not supported on Onshape.")
    if params.get("constraints"):
        raise _unsupported(
            "Sketch constraints are not supported on Onshape; the sketch would be under-defined."
        )
    entities: list[dict[str, Any]] = []
    for index, item in enumerate(params["geometry"]):
        kind = item.get("type")
        if kind == "rectangle":
            entities.extend(_rectangle(sketch_id, index, item))
        elif kind == "circle":
            entities.append(_circle(sketch_id, index, item))
        else:
            raise _unsupported(f"Sketch geometry '{kind}' is not supported on Onshape.")
    return {
        "btType": "BTMSketch-151",
        "featureType": "newSketch",
        "name": sketch_id,
        "suppressed": False,
        "parameters": [
            {
                "btType": "BTMParameterQueryList-148",
                "parameterId": "sketchPlane",
                "queries": [
                    {
                        "btType": "BTMIndividualQuery-138",
                        "queryString": f'query=qCreatedBy(makeId("{PLANE_NAMES[params["plane"]]}"), EntityType.FACE);',
                    }
                ],
            }
        ],
        "entities": entities,
        "constraints": [],
    }


def _circle(sketch_id: str, index: int, item: dict[str, Any]) -> dict[str, Any]:
    center = item["center"]
    return {
        "btType": "BTMSketchCurve-4",
        "entityId": f"{sketch_id}.circle{index}",
        "centerId": f"{sketch_id}.circle{index}.center",
        "geometry": {
            "btType": "BTCurveGeometryCircle-115",
            "radius": meters(item["radius"]),
            "xCenter": meters(center["x"]),
            "yCenter": meters(center["y"]),
            "xDir": 1.0,
            "yDir": 0.0,
            "clockwise": False,
        },
    }


def _rectangle(
    sketch_id: str, index: int, item: dict[str, Any]
) -> list[dict[str, Any]]:
    x0, y0 = item["origin"]["x"], item["origin"]["y"]
    x1, y1 = x0 + item["width"], y0 + item["height"]
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    lines = []
    for side in range(4):
        (ax, ay), (bx, by) = corners[side], corners[(side + 1) % 4]
        dx, dy = bx - ax, by - ay
        length = (dx * dx + dy * dy) ** 0.5
        lines.append(
            {
                "btType": "BTMSketchCurveSegment-155",
                "entityId": f"{sketch_id}.rect{index}.line{side}",
                "startPointId": f"{sketch_id}.rect{index}.line{side}.start",
                "endPointId": f"{sketch_id}.rect{index}.line{side}.end",
                "startParam": 0.0,
                "endParam": meters(length),
                "geometry": {
                    "btType": "BTCurveGeometryLine-117",
                    "pntX": meters(ax),
                    "pntY": meters(ay),
                    "dirX": dx / length,
                    "dirY": dy / length,
                },
            }
        )
    return lines


def extrude_feature(
    feature_id: str, sketch_feature_id: str, depth_mm: float, *, remove: bool
) -> dict[str, Any]:
    """``BTMFeature-134`` extrude of a sketch's regions; ``remove`` cuts instead of adding a new body."""
    return {
        "btType": "BTFeatureDefinitionCall-1406",
        "feature": {
            "btType": "BTMFeature-134",
            "featureType": "extrude",
            "name": feature_id,
            "suppressed": False,
            "parameters": [
                {
                    "btType": "BTMParameterEnum-145",
                    "parameterId": "bodyType",
                    "value": "SOLID",
                    "enumName": "ExtendedToolBodyType",
                },
                {
                    "btType": "BTMParameterEnum-145",
                    "parameterId": "operationType",
                    "value": "REMOVE" if remove else "NEW",
                    "enumName": "NewBodyOperationType",
                },
                {
                    "btType": "BTMParameterQueryList-148",
                    "parameterId": "entities",
                    "queries": [
                        {
                            "btType": "BTMIndividualSketchRegionQuery-140",
                            "featureId": sketch_feature_id,
                        }
                    ],
                },
                {
                    "btType": "BTMParameterEnum-145",
                    "parameterId": "endBound",
                    "value": "BLIND",
                    "enumName": "BoundingType",
                },
                {
                    "btType": "BTMParameterQuantity-147",
                    "parameterId": "depth",
                    "expression": f"{depth_mm:g} mm",
                },
            ],
        },
    }


def refuse_unmapped_extrude_options(params: dict[str, Any]) -> None:
    """Reversed, mid-plane and through-all extrudes have no documented JSON: refuse, never approximate."""
    for key in ("reversed", "midplane", "through_all", "up_to"):
        if params.get(key):
            raise _unsupported(
                f"'{key}' is not supported on Onshape (the public docs show only a blind, one-sided extrude)."
            )


def primitive_steps(operation: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Steps (normalized operations) that build a box or cylinder as sketch + extrude, origin at 0,0."""
    if operation == "create_box":
        geometry = [
            {
                "type": "rectangle",
                "origin": {"x": 0.0, "y": 0.0},
                "width": params["length"],
                "height": params["width"],
            }
        ]
        height = params["height"]
    elif operation == "create_cylinder":
        geometry = [
            {
                "type": "circle",
                "center": {"x": 0.0, "y": 0.0},
                "radius": params["radius"],
            }
        ]
        height = params["height"]
    else:
        raise _unsupported(f"'{operation}' is not supported on Onshape.")
    sketch = {
        "operation": "create_sketch",
        "params": {
            "sketch_id": "base_sketch",
            "plane": "XY",
            "plane_offset": 0.0,
            "geometry": geometry,
            "constraints": [],
        },
    }
    pad = {
        "operation": "add_pad",
        "params": {
            "feature_id": "base_solid",
            "sketch_id": "base_sketch",
            "length": height,
        },
    }
    return [sketch, pad]
