
import pytest

from cad_engine.operations.create_box import create_box
from cad_engine.schemas.operation import CreateBoxOperation


@pytest.mark.freecad
def test_create_box_with_freecad():
    operation = CreateBoxOperation(
        operation="create_box",
        parameters={
            "length": 100.0,
            "width": 60.0,
            "height": 20.0,
        },
    )

    result = create_box(
        operation,
        output_name="test_box_100x60x20.FCStd",
    )

    assert result["success"] is True
    assert result["operation"] == "create_box"

    geometry = result["geometry"]

    assert geometry["valid"] is True
    assert geometry["solid_count"] == 1

    assert geometry["volume_mm3"] == pytest.approx(
        120000.0,
        rel=1e-7,
    )

    bounds = geometry["bounding_box_mm"]

    assert bounds["x"] == pytest.approx(100.0)
    assert bounds["y"] == pytest.approx(60.0)
    assert bounds["z"] == pytest.approx(20.0)

    from pathlib import Path

    assert Path(result["file"]).is_file()
