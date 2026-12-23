"""F33 stage (a): compatibility of the D-048 breaking parameters.

``create_drawing.projection`` and ``add_view.show_hidden`` are required (no default). A caller that
passes exactly what F24 drew today (third-angle, hidden lines off) still validates, and every other
shape is refused. Unknown keys stay refused (strict models).
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cad_engine.executor.primitives import validate_params
from cad_engine.schemas.drawing import normalize_drawing_params
from common.errors import CADError


def _m(value: float) -> dict[str, object]:
    return {"value": value, "unit": "mm"}


def _create(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "source_document": "plate",
        "sheet": "A3",
        "standard": "ISO",
        "scale": 1.0,
        "projection": "third_angle",
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def _add_view(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "view_id": "front",
        "direction": "front",
        "position": {"x": _m(100), "y": _m(100)},
        "show_hidden": False,
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def test_the_f24_equivalent_create_call_still_validates_unchanged() -> None:
    out = normalize_drawing_params("create_drawing", _create())
    assert out == {
        "source_document": "plate",
        "sheet": "A3",
        "standard": "ISO",
        "scale": 1.0,
        "projection": "third_angle",
    }


def test_the_f24_equivalent_add_view_call_still_validates() -> None:
    out = normalize_drawing_params("add_view", _add_view())
    assert out["show_hidden"] is False and out["direction"] == "front"


@pytest.mark.parametrize("projection", [None, "", "third-angle", "THIRD_ANGLE"])
def test_projection_is_required_and_exact(projection: object) -> None:
    with pytest.raises(ValidationError):
        normalize_drawing_params("create_drawing", _create(projection=projection))


def test_a_create_call_without_projection_is_refused_with_missing() -> None:
    params = _create()
    del params["projection"]
    with pytest.raises(CADError) as info:
        validate_params("create_drawing", params)
    assert info.value.code.value == "MISSING_REQUIRED_PARAMETER"


def test_asme_accepts_third_angle_only() -> None:
    normalize_drawing_params("create_drawing", _create(standard="ASME"))
    with pytest.raises(ValidationError):
        normalize_drawing_params(
            "create_drawing", _create(standard="ASME", projection="first_angle")
        )


def test_first_angle_is_accepted_for_iso_only_when_asked() -> None:
    out = normalize_drawing_params("create_drawing", _create(projection="first_angle"))
    assert out["projection"] == "first_angle"


def test_export_accepts_dxf_and_refuses_other_formats() -> None:
    ok = normalize_drawing_params("export_drawing", {"format": "DXF", "name": "p"})
    assert ok == {"format": "DXF", "name": "p"}
    for other in ("STEP", "dxf", "PNG"):
        with pytest.raises(ValidationError):
            normalize_drawing_params("export_drawing", {"format": other, "name": "p"})


def test_show_hidden_is_required() -> None:
    params = _add_view()
    del params["show_hidden"]
    with pytest.raises(CADError) as info:
        validate_params("add_view", params)
    assert info.value.code.value == "MISSING_REQUIRED_PARAMETER"


@pytest.mark.parametrize("value", [None, "yes", 1])
def test_show_hidden_must_be_a_boolean(value: object) -> None:
    with pytest.raises(ValidationError):
        normalize_drawing_params("add_view", _add_view(show_hidden=value))


def test_unknown_keys_are_still_refused_on_both_operations() -> None:
    with pytest.raises(ValidationError):
        normalize_drawing_params("create_drawing", _create(colour="red"))
    with pytest.raises(ValidationError):
        normalize_drawing_params("add_view", _add_view(hidden="yes"))


def test_a_stored_pre_f33_record_is_refused_not_replayed() -> None:
    """An operation record written before D-048 has no projection, so validation refuses it.

    The executor validates before it looks at the replay record, so a stale record is never
    returned as a success for a call that no longer matches the contract.
    """
    old_create = {
        "source_document": "plate",
        "sheet": "A3",
        "standard": "ISO",
        "scale": 1.0,
    }
    old_add = {
        "view_id": "front",
        "direction": "front",
        "position": {"x": _m(100), "y": _m(100)},
    }
    with pytest.raises(CADError):
        validate_params("create_drawing", old_create)
    with pytest.raises(CADError):
        validate_params("add_view", old_add)
