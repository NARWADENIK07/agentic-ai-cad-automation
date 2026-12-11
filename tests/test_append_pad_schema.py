
import pytest
from pydantic import ValidationError

from cad_engine.schemas.operation import AppendPadOperation


def make_append_pad_request():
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


def test_valid_append_pad_schema():
    operation = AppendPadOperation.model_validate(
        make_append_pad_request()
    )

    assert operation.operation == "append_pad"
    assert operation.parameters.length == 15.0


def test_reject_append_pad_on_xz_plane():
    request = make_append_pad_request()
    request["parameters"]["plane"] = "XZ"

    with pytest.raises(ValidationError):
        AppendPadOperation.model_validate(request)


def test_reject_invalid_append_pad_length():
    request = make_append_pad_request()
    request["parameters"]["length"] = 0.0

    with pytest.raises(ValidationError):
        AppendPadOperation.model_validate(request)
