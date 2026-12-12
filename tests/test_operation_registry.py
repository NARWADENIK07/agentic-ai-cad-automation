
import pytest

from pydantic import ValidationError

from cad_engine.registry.operation_registry import (
    OperationRegistry,
    OperationRegistryError,
)


def test_registry_contains_all_seven_creation_operations():
    registry = OperationRegistry()

    assert registry.list_operations() == [
        "create_box",
        "create_cone",
        "create_cylinder",
        "create_pad",
        "create_pocket",
        "create_sketch",
        "create_sphere",
    ]


def test_registry_returns_box_handler():
    registry = OperationRegistry()

    handler = registry.get_handler("create_box")

    assert callable(handler)


def test_registry_rejects_unknown_handler():
    registry = OperationRegistry()

    with pytest.raises(OperationRegistryError):
        registry.get_handler("create_unknown")


def test_registry_validates_payload_before_dispatch(monkeypatch):
    registry = OperationRegistry()
    captured = {}

    def fake_handler(operation, executor=None):
        captured["operation"] = operation
        return {"success": True}

    monkeypatch.setitem(
        registry._handlers,
        "create_box",
        fake_handler,
    )

    payload = {
        "operation": "create_box",
        "parameters": {
            "length": 100,
            "width": 60,
            "height": 20,
        },
    }

    result = registry.execute(payload)

    assert result == {"success": True}
    assert captured["operation"].operation == "create_box"
    assert captured["operation"].parameters.length == 100


def test_registry_rejects_invalid_parameters():
    registry = OperationRegistry()

    payload = {
        "operation": "create_box",
        "parameters": {
            "length": 100,
            "width": 0,
            "height": 20,
        },
    }

    with pytest.raises(ValidationError):
        registry.execute(payload)


def test_registry_rejects_unknown_operation():
    registry = OperationRegistry()

    payload = {
        "operation": "create_unknown",
        "parameters": {},
    }

    with pytest.raises(ValidationError):
        registry.execute(payload)


def test_registry_passes_custom_output_name(monkeypatch):
    registry = OperationRegistry()
    captured = {}

    def fake_handler(operation, executor=None, output_name="default.FCStd"):
        captured["output_name"] = output_name
        return {"success": True}

    monkeypatch.setitem(
        registry._handlers,
        "create_box",
        fake_handler,
    )

    payload = {
        "operation": "create_box",
        "parameters": {
            "length": 100,
            "width": 60,
            "height": 20,
        },
    }

    registry.execute(payload, output_name="test_box.FCStd")

    assert captured["output_name"] == "test_box.FCStd"
