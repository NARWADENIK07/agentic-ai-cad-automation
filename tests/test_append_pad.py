from pathlib import Path

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.document_manager.manager import DocumentManager
from cad_engine.operations.create_pad import create_pad
from cad_engine.schemas.operation import (
    AppendPadOperation,
    CreatePadOperation,
)


def create_source_pad(output_name):
    """Create a 100 x 60 x 20 mm source document."""

    operation = CreatePadOperation.model_validate(
        {
            "operation": "create_pad",
            "parameters": {
                "name": "BasePad",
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
    )

    result = create_pad(
        operation,
        output_name=output_name,
    )

    assert result["success"] is True

    return OUTPUT_DIR / output_name


def make_append_pad_operation(x=20.0):
    """Create a validated Append Pad operation."""

    return AppendPadOperation.model_validate(
        {
            "operation": "append_pad",
            "parameters": {
                "name": "AppendedPad",
                "plane": "XY",
                "geometries": [
                    {
                        "type": "rectangle",
                        "x": x,
                        "y": 20.0,
                        "width": 30.0,
                        "height": 20.0,
                    }
                ],
                "constraints": [],
                "length": 15.0,
                "reversed": False,
            },
        }
    )


@pytest.mark.freecad
def test_append_pad_to_existing_document():
    """Verify that a Pad is successfully appended."""

    source_path = create_source_pad("test_append_pad_source.FCStd")
    step_path = source_path.with_suffix(".STEP")
    original_step_content = step_path.read_bytes()

    manager = DocumentManager()

    operation = make_append_pad_operation()

    result = manager.apply_pad(
        source_path,
        operation,
    )

    assert Path(result["step_path"]).is_file()
    assert Path(result["step_backup_path"]).is_file()

    updated_step_content = Path(result["step_path"]).read_bytes()

    assert updated_step_content
    assert updated_step_content != original_step_content

    assert result["success"] is True

    assert result["previous_tip"] == "Pad"
    assert result["new_tip"] == "AppendedPad"

    assert result["added_volume"] == pytest.approx(9000.0)
    assert result["expected_volume"] == pytest.approx(129000.0)
    assert result["volume"] == pytest.approx(129000.0)

    assert result["solid_count"] == 1

    assert source_path.is_file()

    # Verify the updated document can be reopened and inspected.
    inspection = manager.inspect_document(source_path)

    body = inspection["document"]["bodies"][0]

    assert body["volume"] == pytest.approx(129000.0)
    assert body["solid_count"] == 1
    assert body["shape_valid"] is True
    assert body["tip"]["name"] == "AppendedPad"


@pytest.mark.freecad
def test_failed_pad_preserves_original_document():
    """Verify that an invalid Pad does not modify the source document."""

    source_path = create_source_pad("test_failed_append_pad_source.FCStd")

    manager = DocumentManager()

    # x=90 and width=30 exceed the source document's 100 mm width.
    operation = make_append_pad_operation(x=90.0)

    with pytest.raises(Exception):
        manager.apply_pad(
            source_path,
            operation,
        )

    # The original document must still exist.
    assert source_path.is_file()

    # Verify the original geometry was preserved.
    inspection = manager.inspect_document(source_path)

    print("\nDOCUMENT INSPECTION RESULT:")
    print(inspection)

    assert inspection["document"]["bodies"][0]["volume"] == pytest.approx(120000.0)

    assert inspection["document"]["bodies"][0]["tip"]["name"] == "Pad"

    assert inspection["document"]["bodies"][0]["shape_valid"] is True
