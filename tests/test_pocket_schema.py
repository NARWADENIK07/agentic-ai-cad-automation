
import pytest
from pydantic import ValidationError

from cad_engine.schemas.operation import CreatePocketOperation


def valid_pocket_request():
    return {
        "operation": "create_pocket",
        "parameters": {
            "name": "TestPocket",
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


def test_valid_pocket_schema():
    operation = CreatePocketOperation.model_validate(
        valid_pocket_request()
    )

    assert operation.operation == "create_pocket"
    assert operation.parameters.base_width == 100.0
    assert operation.parameters.pocket_depth == 10.0


def test_reject_pocket_outside_base_width():
    request = valid_pocket_request()
    request["parameters"]["pocket_x"] = 80.0

    with pytest.raises(ValidationError):
        CreatePocketOperation.model_validate(request)


def test_reject_pocket_deeper_than_base():
    request = valid_pocket_request()
    request["parameters"]["pocket_depth"] = 25.0

    with pytest.raises(ValidationError):
        CreatePocketOperation.model_validate(request)


def test_reject_zero_pocket_depth():
    request = valid_pocket_request()
    request["parameters"]["pocket_depth"] = 0.0

    with pytest.raises(ValidationError):
        CreatePocketOperation.model_validate(request)
