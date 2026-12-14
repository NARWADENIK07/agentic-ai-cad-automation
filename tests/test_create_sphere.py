import pytest

import math
from pathlib import Path

from cad_engine.operations.create_sphere import create_sphere
from cad_engine.schemas.operation import CreateSphereOperation


@pytest.mark.freecad
def test_create_sphere_with_freecad():

    operation = CreateSphereOperation(
        operation="create_sphere",
        parameters={
            "radius": 30.0,
        },
    )

    result = create_sphere(
        operation,
        output_name="test_sphere_r30.FCStd",
    )

    expected_volume = (4 / 3) * math.pi * (30 ** 3)

    assert result["success"] is True
    assert result["operation"] == "create_sphere"

    assert result["geometry"]["valid"] is True
    assert result["geometry"]["solid_count"] == 1

    assert abs(
        result["geometry"]["volume_mm3"] - expected_volume
    ) < 0.001

    bounding_box = result["geometry"]["bounding_box_mm"]

    assert abs(bounding_box["length"] - 60) < 0.001
    assert abs(bounding_box["width"] - 60) < 0.001
    assert abs(bounding_box["height"] - 60) < 0.001

    assert Path(result["file"]).is_file()
