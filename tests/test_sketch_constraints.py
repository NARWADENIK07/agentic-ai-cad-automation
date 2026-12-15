import pytest
from pydantic import ValidationError

from cad_engine.schemas.operation import CreateSketchOperation


def make_request(constraints):
    return {
        "operation": "create_sketch",
        "parameters": {
            "name": "TestSketch",
            "plane": "XY",
            "geometries": [
                {
                    "type": "rectangle",
                    "x": 0.0,
                    "y": 0.0,
                    "width": 100.0,
                    "height": 60.0,
                }
            ],
            "constraints": constraints,
        },
    }


def test_valid_horizontal_constraint():
    request = make_request([{"type": "horizontal", "geometry_index": 0}])

    operation = CreateSketchOperation.model_validate(request)

    assert operation.parameters.constraints[0].type == "horizontal"


def test_valid_vertical_constraint():
    request = make_request([{"type": "vertical", "geometry_index": 1}])

    operation = CreateSketchOperation.model_validate(request)

    assert operation.parameters.constraints[0].type == "vertical"


def test_valid_coincident_constraint():
    request = make_request(
        [
            {
                "type": "coincident",
                "geometry_index_1": 0,
                "point_index_1": 2,
                "geometry_index_2": 1,
                "point_index_2": 1,
            }
        ]
    )

    operation = CreateSketchOperation.model_validate(request)

    assert operation.parameters.constraints[0].type == "coincident"


def test_valid_distance_constraint():
    request = make_request(
        [
            {
                "type": "distance",
                "geometry_index": 0,
                "value": 100.0,
            }
        ]
    )

    operation = CreateSketchOperation.model_validate(request)

    assert operation.parameters.constraints[0].value == 100.0


def test_reject_negative_distance():
    request = make_request(
        [
            {
                "type": "distance",
                "geometry_index": 0,
                "value": -100.0,
            }
        ]
    )

    with pytest.raises(ValidationError):
        CreateSketchOperation.model_validate(request)


def test_reject_invalid_geometry_index():
    request = make_request([{"type": "horizontal", "geometry_index": -1}])

    with pytest.raises(ValidationError):
        CreateSketchOperation.model_validate(request)


def test_reject_invalid_point_index():
    request = make_request(
        [
            {
                "type": "coincident",
                "geometry_index_1": 0,
                "point_index_1": 3,
                "geometry_index_2": 1,
                "point_index_2": 1,
            }
        ]
    )

    with pytest.raises(ValidationError):
        CreateSketchOperation.model_validate(request)
