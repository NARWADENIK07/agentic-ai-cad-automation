
import pytest

from cad_engine.schemas.operation import CreateSketchOperation


def test_valid_sketch():
    operation = CreateSketchOperation(
        operation="create_sketch",
        parameters={
            "name": "MySketch",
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

    assert operation.operation == "create_sketch"
    assert operation.parameters.plane == "XY"
    assert len(operation.parameters.geometries) == 2


def test_reject_zero_radius():
    with pytest.raises(ValueError):
        CreateSketchOperation(
            operation="create_sketch",
            parameters={
                "geometries": [
                    {
                        "type": "circle",
                        "center_x": 0,
                        "center_y": 0,
                        "radius": 0,
                    }
                ]
            },
        )


def test_reject_identical_line_points():
    with pytest.raises(ValueError):
        CreateSketchOperation(
            operation="create_sketch",
            parameters={
                "geometries": [
                    {
                        "type": "line",
                        "start_x": 10,
                        "start_y": 10,
                        "end_x": 10,
                        "end_y": 10,
                    }
                ]
            },
        )


def test_reject_invalid_plane():
    with pytest.raises(ValueError):
        CreateSketchOperation(
            operation="create_sketch",
            parameters={
                "plane": "AB",
                "geometries": [
                    {
                        "type": "line",
                        "start_x": 0,
                        "start_y": 0,
                        "end_x": 10,
                        "end_y": 10,
                    }
                ],
            },
        )


def test_reject_empty_sketch():
    with pytest.raises(ValueError):
        CreateSketchOperation(
            operation="create_sketch",
            parameters={
                "geometries": []
            },
        )




def test_valid_rectangle():
    operation = CreateSketchOperation(
        operation="create_sketch",
        parameters={
            "geometries": [
                {
                    "type": "rectangle",
                    "x": 0,
                    "y": 0,
                    "width": 100,
                    "height": 60,
                }
            ]
        },
    )

    assert operation.operation == "create_sketch"


def test_reject_zero_rectangle_width():
    with pytest.raises(ValueError):
        CreateSketchOperation(
            operation="create_sketch",
            parameters={
                "geometries": [
                    {
                        "type": "rectangle",
                        "x": 0,
                        "y": 0,
                        "width": 0,
                        "height": 60,
                    }
                ]
            },
        )
