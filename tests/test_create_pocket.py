
import pytest

from cad_engine.schemas.operation import CreatePocketOperation
from cad_engine.operations.create_pocket import create_pocket


@pytest.mark.freecad
def test_create_pocket_with_freecad():

    request = {
        "operation": "create_pocket",
        "parameters": {
            "name": "TestRectangularPocket",

            "base_width": 100.0,
            "base_height": 60.0,
            "base_pad_length": 20.0,

            "pocket_x": 35.0,
            "pocket_y": 20.0,
            "pocket_width": 30.0,
            "pocket_height": 20.0,
            "pocket_depth": 10.0,
        },
    }

    operation = CreatePocketOperation.model_validate(request)

    result = create_pocket(
        operation,
        output_name="test_rectangular_pocket.FCStd",
    )

    assert result["success"] is True
    assert result["operation"] == "create_pocket"

    assert result["base_solid_count"] == 1
    assert result["solid_count"] == 1
    assert result["shape_valid"] is True

    assert result["base_volume"] == pytest.approx(
        120000.0,
        rel=1e-6,
    )

    assert result["expected_removed_volume"] == pytest.approx(
        6000.0,
        rel=1e-6,
    )

    assert result["expected_final_volume"] == pytest.approx(
        114000.0,
        rel=1e-6,
    )

    assert result["volume"] == pytest.approx(
        114000.0,
        rel=1e-6,
    )

    assert result["base_sketch_geometry_count"] == 4
    assert result["pocket_sketch_geometry_count"] == 4

    assert result["output_path"].endswith(
        "test_rectangular_pocket.FCStd"
    )

    assert result["step_path"].endswith(
        "test_rectangular_pocket.STEP"
    )

    assert result["execution_duration_seconds"] > 0
