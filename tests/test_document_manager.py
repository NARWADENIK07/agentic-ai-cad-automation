import pytest
from pathlib import Path

from backend.app.core.environment_check import OUTPUT_DIR

from cad_engine.document_manager.manager import (
    DocumentManager,
    DocumentManagerError,
)
from cad_engine.schemas.operation import CreatePadOperation, CreatePocketOperation
from cad_engine.operations.create_pad import create_pad


def test_inspect_existing_freecad_document():
    # 1. Create a real FreeCAD document using existing Pad operation.
    pad_request = {
        "operation": "create_pad",
        "parameters": {
            "name": "DocumentManagerTestPad",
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

    pad_operation = CreatePadOperation.model_validate(pad_request)

    pad_result = create_pad(
        pad_operation,
        output_name="document_manager_test_source.FCStd",
    )

    assert pad_result["success"] is True

    # 2. Inspect the existing saved document.
    document_path = OUTPUT_DIR / "document_manager_test_source.FCStd"

    manager = DocumentManager()

    result = manager.inspect_document(document_path)

    # 3. Validate document information.
    assert result["success"] is True
    assert result["operation"] == "inspect_document"

    document = result["document"]

    assert document["object_count"] > 0
    assert document["body_count"] == 1

    # 4. Validate Body and feature history.
    body = document["bodies"][0]

    assert body["feature_count"] >= 2
    assert body["tip"] is not None
    assert body["tip"]["type_id"] == "PartDesign::Pad"

    # 5. Validate geometry.
    assert body["solid_count"] == 1
    assert body["shape_valid"] is True

    assert body["volume"] == pytest.approx(
        120000.0,
        rel=1e-6,
    )

    assert result["execution_duration_seconds"] > 0


def make_pocket_operation(
    pocket_x=35.0,
    pocket_width=30.0,
    base_width=100.0,
):
    request = {
        "operation": "create_pocket",
        "parameters": {
            "name": "AppendedPocket",

            # Declared dimensions used by schema validation.
            "base_width": base_width,
            "base_height": 60.0,
            "base_pad_length": 20.0,

            "pocket_x": pocket_x,
            "pocket_y": 20.0,
            "pocket_width": pocket_width,
            "pocket_height": 20.0,
            "pocket_depth": 10.0,
        },
    }

    return CreatePocketOperation.model_validate(request)


def create_source_pad(output_name):
    request = {
        "operation": "create_pad",
        "parameters": {
            "name": "DocumentManagerSourcePad",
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

    return create_pad(
        operation,
        output_name=output_name,
    )


def test_append_pocket_to_existing_document():
    source_path = OUTPUT_DIR / "append_pocket_source.FCStd"

    create_source_pad("append_pocket_source.FCStd")

    # Save the original STEP export so we can verify it is regenerated.
    step_path = source_path.with_suffix(".STEP")
    assert step_path.is_file(), (
        f"Expected the source STEP file to exist: {step_path}"
    )
    original_step_content = step_path.read_bytes()

    manager = DocumentManager()

    result = manager.apply_pocket(
        source_path,
        make_pocket_operation(),
    )

    assert result["success"] is True
    assert result["operation"] == "append_pocket"

    assert result["previous_tip"] == "Pad"
    assert result["new_tip"] == "AppendedPocket"

    assert result["original_volume"] == pytest.approx(
        120000.0,
        rel=1e-6,
    )

    assert result["removed_volume"] == pytest.approx(
        6000.0,
        rel=1e-6,
    )

    assert result["volume"] == pytest.approx(
        114000.0,
        rel=1e-6,
    )

    assert result["solid_count"] == 1
    assert result["shape_valid"] is True

    assert Path(result["document_path"]).is_file()
    assert Path(result["backup_path"]).is_file()

    # Verify synchronized STEP export and backup.
    assert Path(result["step_path"]).is_file()
    assert Path(result["step_backup_path"]).is_file()

    updated_step_content = Path(result["step_path"]).read_bytes()

    assert updated_step_content
    assert updated_step_content != original_step_content

    # Reopen the updated file and verify its latest feature.
    inspection = manager.inspect_document(source_path)

    body = inspection["document"]["bodies"][0]

    assert body["tip"]["name"] == "AppendedPocket"
    assert body["solid_count"] == 1
    assert body["shape_valid"] is True
    assert body["volume"] == pytest.approx(
        114000.0,
        rel=1e-6,
    )


def test_failed_pocket_preserves_original_document():
    source_path = OUTPUT_DIR / "failed_append_pocket_source.FCStd"

    create_source_pad("failed_append_pocket_source.FCStd")

    manager = DocumentManager()

    # This profile passes the Pydantic schema because its
    # declared base width is 120 mm, but exceeds the actual
    # source solid when positioned at X=80 with width=30.
    invalid_operation = make_pocket_operation(
        pocket_x=80.0,
        pocket_width=30.0,
        base_width=120.0,
    )

    with pytest.raises(DocumentManagerError):
        manager.apply_pocket(
            source_path,
            invalid_operation,
        )

    # The original file must remain inspectable and unchanged.
    inspection = manager.inspect_document(source_path)

    body = inspection["document"]["bodies"][0]

    assert body["tip"]["type_id"] == "PartDesign::Pad"
    assert body["solid_count"] == 1
    assert body["shape_valid"] is True
    assert body["volume"] == pytest.approx(
        120000.0,
        rel=1e-6,
    )
