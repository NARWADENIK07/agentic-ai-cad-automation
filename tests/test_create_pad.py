
import pytest

from cad_engine.schemas.operation import CreatePadOperation
from cad_engine.operations.create_pad import create_pad


@pytest.mark.freecad
def test_create_pad_with_freecad():

    request = {
        "operation": "create_pad",
        "parameters": {
            "name": "TestRectangularPad",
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
            "constraints": [],
            "length": 20.0,
            "reversed": False,
        },
    }

    operation = CreatePadOperation.model_validate(request)

    result = create_pad(
        operation,
        output_name="test_rectangular_pad.FCStd",
    )

    assert result["success"] is True
    assert result["operation"] == "create_pad"

    assert result["geometry_count"] == 4
    assert result["solid_count"] == 1
    assert result["shape_valid"] is True

    assert result["pad_length"] == pytest.approx(20.0)
    assert result["profile_width"] == pytest.approx(100.0)
    assert result["profile_height"] == pytest.approx(60.0)

    assert result["volume"] == pytest.approx(
        120000.0,
        rel=1e-6,
    )

    assert result["output_path"].endswith(
        "test_rectangular_pad.FCStd"
    )

    assert result["step_path"].endswith(
        "test_rectangular_pad.STEP"
    )

    assert result["execution_duration_seconds"] > 0
