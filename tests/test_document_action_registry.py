
import pytest

from pathlib import Path

from pydantic import ValidationError

from cad_engine.registry.document_action_registry import (
    DocumentActionRegistry,
    DocumentActionRegistryError,
)

from cad_engine.schemas.operation import (
    AppendPadOperation,
    CreatePocketOperation,
)


class FakeDocumentManager:
    """Fake manager for testing registry dispatch without FreeCAD."""

    def __init__(self):
        self.last_action = None
        self.last_path = None
        self.last_operation = None

    def inspect_document(self, document_path):
        self.last_action = "inspect_document"
        self.last_path = document_path

        return {
            "success": True,
            "operation": "inspect_document",
        }

    def apply_pad(self, document_path, operation):
        self.last_action = "append_pad"
        self.last_path = document_path
        self.last_operation = operation

        return {
            "success": True,
            "operation": "append_pad",
        }

    def apply_pocket(self, document_path, operation):
        self.last_action = "append_pocket"
        self.last_path = document_path
        self.last_operation = operation

        return {
            "success": True,
            "operation": "append_pocket",
        }


@pytest.fixture
def manager():
    return FakeDocumentManager()


@pytest.fixture
def registry(manager):
    return DocumentActionRegistry(
        document_manager=manager
    )


def make_pad_payload():
    return {
        "operation": "append_pad",
        "parameters": {
            "name": "AppendedPad",
            "plane": "XY",
            "geometries": [
                {
                    "type": "rectangle",
                    "x": 20.0,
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


def make_pocket_payload():
    return {
        "operation": "create_pocket",
        "parameters": {
            "name": "AppendedPocket",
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


def test_list_actions(registry):
    assert registry.list_actions() == [
        "append_pad",
        "append_pocket",
        "inspect_document",
    ]


def test_unknown_action_rejected(registry):
    with pytest.raises(DocumentActionRegistryError):
        registry.get_handler("delete_document")


def test_inspect_document_dispatch(registry, manager):
    result = registry.execute(
        action_name="inspect_document",
        document_path="output/test.FCStd",
    )

    assert result["success"] is True
    assert manager.last_action == "inspect_document"
    assert manager.last_path == Path("output/test.FCStd")


def test_append_pad_dispatch(registry, manager):
    result = registry.execute(
        action_name="append_pad",
        document_path="output/test.FCStd",
        operation=make_pad_payload(),
    )

    assert result["success"] is True
    assert manager.last_action == "append_pad"
    assert isinstance(
        manager.last_operation,
        AppendPadOperation,
    )


def test_append_pocket_dispatch(registry, manager):
    result = registry.execute(
        action_name="append_pocket",
        document_path="output/test.FCStd",
        operation=make_pocket_payload(),
    )

    assert result["success"] is True
    assert manager.last_action == "append_pocket"
    assert isinstance(
        manager.last_operation,
        CreatePocketOperation,
    )


def test_append_pad_requires_operation(registry):
    with pytest.raises(DocumentActionRegistryError):
        registry.execute(
            action_name="append_pad",
            document_path="output/test.FCStd",
        )


def test_invalid_pad_payload_rejected(registry):
    with pytest.raises(ValidationError):
        registry.execute(
            action_name="append_pad",
            document_path="output/test.FCStd",
            operation={
                "operation": "append_pad",
                "parameters": {},
            },
        )


def test_wrong_operation_type_rejected(registry):
    with pytest.raises(ValidationError):
        registry.execute(
            action_name="append_pad",
            document_path="output/test.FCStd",
            operation=make_pocket_payload(),
        )


def test_empty_document_path_rejected(registry):
    with pytest.raises(DocumentActionRegistryError):
        registry.execute(
            action_name="inspect_document",
            document_path=" ",
        )


def test_inspect_rejects_unexpected_operation(registry):
    with pytest.raises(DocumentActionRegistryError):
        registry.execute(
            action_name="inspect_document",
            document_path="output/test.FCStd",
            operation={},
        )
