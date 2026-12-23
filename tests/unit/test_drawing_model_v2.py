"""F33 Step 2a: drawing data v2 (C15, ADR D-046) loads F24-era data unchanged.

The F24-era dicts below are typed out by hand in the shape F24 emitted before F33. They must load
into the v2 model with the defaults the ADR names, and unknown keys must still be refused.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from engineering.drawing_engine.models import DrawingModel, ViewModel

# Hand-written, F24 shape (no kind, label, hidden_edges, projection, title_block, notes, spec_hash).
F24_ERA_DRAWING = {
    "title": "Flagship plate",
    "source_document": "plate",
    "source_sha256": "a" * 64,
    "sheet": "A3",
    "standard": "ISO",
    "scale": 1.0,
    "units": "mm",
    "views": [
        {
            "id": "front",
            "direction": "front",
            "scale": 1.0,
            "center_mm": [148.5, 210.0],
            "bounds": {"min": [-60.0, -40.0], "max": [60.0, 40.0]},
            "edges": [[[-60.0, -40.0], [60.0, -40.0]]],
        }
    ],
    "dimensions": [
        {
            "id": "dim_overall_x",
            "view": "front",
            "kind": "length",
            "axis": "x",
            "value_mm": 120.0,
            "source": "measured",
            "p1": [-60.0, -40.0],
            "p2": [60.0, -40.0],
        }
    ],
    "skipped": [],
}


def test_f24_era_drawing_loads_with_the_adr_defaults() -> None:
    model = DrawingModel.model_validate(F24_ERA_DRAWING)
    # Values written by hand from the input above and from ADR D-046.
    assert model.projection == "third_angle"
    assert model.title_block == {}
    assert model.notes == []
    assert model.spec_hash is None
    view = model.views[0]
    assert view.kind == "orthographic"
    assert view.label is None
    assert view.hidden_edges == []
    assert view.edges == [[(-60.0, -40.0), (60.0, -40.0)]]
    assert model.dimensions[0].value_mm == 120.0


def test_f24_era_drawing_round_trips_unchanged() -> None:
    model = DrawingModel.model_validate(F24_ERA_DRAWING)
    dumped = model.model_dump()
    # The dump carries the v2 keys (they are defined), but the content is unchanged from F24.
    assert dumped["projection"] == "third_angle"
    assert dumped["views"][0]["hidden_edges"] == []
    assert DrawingModel.model_validate(dumped) == model


def test_unknown_key_is_still_refused_on_the_drawing() -> None:
    with pytest.raises(ValidationError):
        DrawingModel.model_validate({**F24_ERA_DRAWING, "bogus": 1})


def test_unknown_key_is_still_refused_on_a_view() -> None:
    bad = {**F24_ERA_DRAWING, "views": [{**F24_ERA_DRAWING["views"][0], "bogus": 1}]}
    with pytest.raises(ValidationError):
        DrawingModel.model_validate(bad)


def test_v2_fields_are_accepted_when_given() -> None:
    v2 = {
        **F24_ERA_DRAWING,
        "projection": "first_angle",
        "title_block": {"title": "Flagship plate"},
        "notes": ["Units: mm"],
        "spec_hash": "c" * 64,
        "views": [
            {
                **F24_ERA_DRAWING["views"][0],
                "kind": "section",
                "label": "A",
                "hidden_edges": [[[0.0, 0.0], [1.0, 0.0]]],
            }
        ],
    }
    model = DrawingModel.model_validate(v2)
    assert model.projection == "first_angle"
    assert model.views[0].kind == "section"
    assert model.views[0].label == "A"
    assert model.views[0].hidden_edges == [[(0.0, 0.0), (1.0, 0.0)]]


@pytest.mark.parametrize(
    ("field", "value"),
    [("projection", "fourth_angle"), ("kind", "exploded")],
)
def test_unknown_enum_values_are_refused(field: str, value: str) -> None:
    if field == "projection":
        bad = {**F24_ERA_DRAWING, "projection": value}
    else:
        bad = {
            **F24_ERA_DRAWING,
            "views": [{**F24_ERA_DRAWING["views"][0], "kind": value}],
        }
    with pytest.raises(ValidationError):
        DrawingModel.model_validate(bad)


def test_view_model_defaults_alone() -> None:
    view = ViewModel.model_validate(F24_ERA_DRAWING["views"][0])
    assert view.kind == "orthographic"
    assert view.label is None
    assert view.hidden_edges == []


# ADR D-046 amendment: ``left`` is a view direction (optional on read; F24-era data is unchanged).


def test_left_is_an_accepted_view_direction_on_the_model() -> None:
    view = ViewModel.model_validate(
        {**F24_ERA_DRAWING["views"][0], "direction": "left"}
    )
    assert view.direction == "left"
    assert view.kind == "orthographic"


def test_f24_era_drawing_still_loads_after_the_left_amendment() -> None:
    model = DrawingModel.model_validate(F24_ERA_DRAWING)
    assert model.views[0].direction == "front"
    assert model.projection == "third_angle"


def test_runtime_add_view_accepts_left_and_refuses_unknown_directions() -> None:
    # ``left`` joined the C13 protocol when the FreeCAD runtime mapped it (F33 stage d).
    from pydantic import ValidationError as PydanticValidationError

    from cad_engine.schemas.drawing import AddViewParams

    base = {
        "view_id": "view_front",
        "show_hidden": False,
        "position": {
            "x": {"value": 10.0, "unit": "mm"},
            "y": {"value": 10.0, "unit": "mm"},
        },
    }
    AddViewParams.model_validate({**base, "direction": "right"})
    AddViewParams.model_validate({**base, "direction": "left"})
    with pytest.raises(PydanticValidationError):
        AddViewParams.model_validate({**base, "direction": "bottom"})
