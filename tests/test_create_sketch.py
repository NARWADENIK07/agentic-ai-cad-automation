import pytest

from cad_engine.operations.create_sketch import create_sketch
from cad_engine.schemas.operation import CreateSketchOperation


@pytest.mark.freecad
def test_create_sketch_with_freecad():

    operation = CreateSketchOperation(
        operation="create_sketch",
        parameters={
            "name": "MyFirstSketch",
            "plane": "XY",
            "geometries": [
                {
                    "type": "line",
                    "start_x": 0,
                    "start_y": 0,
                    "end_x": 100,
                    "end_y": 0,
                },
                {
                    "type": "circle",
                    "center_x": 50,
                    "center_y": 40,
                    "radius": 15,
                },
            ],
        },
    )

    result = create_sketch(
        operation,
        output_name="test_sketch_line_circle.FCStd",
    )

    assert result["success"] is True
    assert result["operation"] == "create_sketch"
    assert result["sketch_name"] == "MyFirstSketch"
    assert result["plane"] == "XY"
    assert result["geometry_count"] == 2
    assert result["geometry_types"] == ["line", "circle"]


@pytest.mark.freecad
def test_create_rectangle_sketch_with_freecad():

    operation = CreateSketchOperation(
        operation="create_sketch",
        parameters={
            "name": "RectangleSketch",
            "plane": "XY",
            "geometries": [
                {
                    "type": "rectangle",
                    "x": 0,
                    "y": 0,
                    "width": 100,
                    "height": 60,
                }
            ],
        },
    )

    result = create_sketch(
        operation,
        output_name="test_rectangle_sketch.FCStd",
    )

    assert result["success"] is True
    assert result["geometry_count"] == 4
    assert result["geometry_types"] == ["rectangle"]


@pytest.mark.freecad
def test_create_constrained_rectangle_with_freecad():

    request = {
        "operation": "create_sketch",
        "parameters": {
            "name": "ConstrainedRectangle",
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
            "constraints": [
                # Existing horizontal and vertical constraints
                {"type": "horizontal", "geometry_index": 0},
                {"type": "vertical", "geometry_index": 1},
                {"type": "horizontal", "geometry_index": 2},
                {"type": "vertical", "geometry_index": 3},

                # Existing coincident constraints
                {
                    "type": "coincident",
                    "geometry_index_1": 0,
                    "point_index_1": 2,
                    "geometry_index_2": 1,
                    "point_index_2": 1,
                },
                {
                    "type": "coincident",
                    "geometry_index_1": 1,
                    "point_index_1": 2,
                    "geometry_index_2": 2,
                    "point_index_2": 1,
                },
                {
                    "type": "coincident",
                    "geometry_index_1": 2,
                    "point_index_1": 2,
                    "geometry_index_2": 3,
                    "point_index_2": 1,
                },
                {
                    "type": "coincident",
                    "geometry_index_1": 3,
                    "point_index_1": 2,
                    "geometry_index_2": 0,
                    "point_index_2": 1,
                },

                # New dimensional constraints
                {
                    "type": "distance",
                    "geometry_index": 0,
                    "value": 100,
                },
                {
                    "type": "distance",
                    "geometry_index": 1,
                    "value": 60,
                },
                {
                    "type": "distance_x",
                    "geometry_index": 0,
                    "point_index": 1,
                    "value": 0,
                },
                {
                    "type": "distance_y",
                    "geometry_index": 0,
                    "point_index": 1,
                    "value": 0,
                },
            ],
        },
    }

    validated_operation = CreateSketchOperation.model_validate(request)

    result = create_sketch(validated_operation)

    assert result["success"] is True
    assert result["geometry_count"] == 4
    assert result["constraint_count"] == 12
    assert len(result["applied_constraints"]) == 12
    assert result["fully_constrained"] is True

