import pytest

import math

from cad_engine.operations.create_cone import create_cone
from cad_engine.schemas.operation import CreateConeOperation


@pytest.mark.freecad
def test_create_cone_with_freecad():
    operation = CreateConeOperation(
        operation="create_cone",
        parameters={
            "base_radius": 25,
            "height": 60,
        },
    )

    result = create_cone(
        operation,
        output_name="test_cone_25x60.FCStd",
    )

    expected_volume = math.pi * 25**2 * 60 / 3

    assert result["success"] is True
    assert result["operation"] == "create_cone"
    assert result["solid_count"] == 1
    assert result["is_valid"] is True
    assert math.isclose(
        result["volume"],
        expected_volume,
        rel_tol=1e-6,
    )
