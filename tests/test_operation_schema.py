
import pytest

from pydantic import ValidationError

from cad_engine.validators.operation_validator import (
    validate_operation,
)


def test_valid_create_box():
    payload = {
        "operation": "create_box",
        "parameters": {
            "length": 100,
            "width": 60,
            "height": 20,
        },
    }

    result = validate_operation(payload)

    assert result.operation == "create_box"
    assert result.parameters.length == 100
    assert result.parameters.width == 60
    assert result.parameters.height == 20


def test_reject_zero_dimension():
    payload = {
        "operation": "create_box",
        "parameters": {
            "length": 100,
            "width": 0,
            "height": 20,
        },
    }

    with pytest.raises(ValidationError):
        validate_operation(payload)


def test_reject_negative_dimension():
    payload = {
        "operation": "create_box",
        "parameters": {
            "length": -100,
            "width": 60,
            "height": 20,
        },
    }

    with pytest.raises(ValidationError):
        validate_operation(payload)


def test_reject_unknown_operation():
    payload = {
        "operation": "create_sphere",
        "parameters": {
            "length": 100,
            "width": 60,
            "height": 20,
        },
    }

    with pytest.raises(ValidationError):
        validate_operation(payload)


def test_reject_unknown_parameter():
    payload = {
        "operation": "create_box",
        "parameters": {
            "length": 100,
            "width": 60,
            "height": 20,
            "depth": 30,
        },
    }

    with pytest.raises(ValidationError):
        validate_operation(payload)


def test_reject_dimension_above_limit():
    payload = {
        "operation": "create_box",
        "parameters": {
            "length": 100001,
            "width": 60,
            "height": 20,
        },
    }

    with pytest.raises(ValidationError):
        validate_operation(payload)
