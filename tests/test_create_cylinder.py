import pytest

import math
from pathlib import Path

from cad_engine.operations.create_cylinder import create_cylinder
from cad_engine.schemas.operation import CreateCylinderOperation


@pytest.mark.freecad
def test_create_cylinder_with_freecad():

    operation = CreateCylinderOperation(
        operation="create_cylinder",
        parameters={
            "radius": 25.0,
            "height": 80.0,
        },
    )

    result = create_cylinder(
        operation,
        output_name="test_cylinder_r25_h80.FCStd",
    )

    expected_volume = math.pi * (25 ** 2) * 80

    assert result["success"] is True
    assert result["operation"] == "create_cylinder"

    assert result["geometry"]["valid"] is True
    assert result["geometry"]["solid_count"] == 1

    assert abs(
        result["geometry"]["volume_mm3"] - expected_volume
    ) < 0.001

    bounding_box = result["geometry"]["bounding_box_mm"]

    assert abs(bounding_box["length"] - 50) < 0.001
    assert abs(bounding_box["width"] - 50) < 0.001
    assert abs(bounding_box["height"] - 80) < 0.001

    assert Path(result["file"]).is_file()
