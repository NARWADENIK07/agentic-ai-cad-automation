"""F33 Step 2a: DrawingSpec v1 (C22, ADR D-046). Valid and refused inputs, hand-written."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from engineering.drawing_engine.spec import DrawingSpec

SHA = "b" * 64


def _spec(**overrides: object) -> dict:
    base: dict = {
        "drawing_spec_version": "1",
        "source_document": "plate",
        "source_revision_id": "rev_1",
        "source_sha256": SHA,
        "standard": "ISO",
        "projection": "first_angle",
        "sheet": "A3",
        "scale": "auto",
        "views": [
            {
                "id": "front",
                "kind": "orthographic",
                "show_hidden": False,
                "direction": "front",
            },
            {
                "id": "top",
                "kind": "orthographic",
                "show_hidden": False,
                "direction": "top",
            },
        ],
    }
    base.update(overrides)
    return base


def test_valid_iso_first_angle_spec_loads_with_the_stated_fields() -> None:
    spec = DrawingSpec.model_validate(_spec())
    assert spec.projection == "first_angle"
    assert spec.scale == "auto"
    assert spec.title_block == {}
    assert spec.notes == []
    assert spec.layout == {}


@pytest.mark.parametrize("scale", ["auto", 0.5, 2.0])
def test_scale_accepts_auto_or_a_positive_ratio(scale: object) -> None:
    DrawingSpec.model_validate(_spec(scale=scale))


@pytest.mark.parametrize("scale", [0, -1.0, "1:2"])
def test_scale_refuses_zero_negative_and_text(scale: object) -> None:
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(_spec(scale=scale))


def test_missing_projection_is_refused_with_no_default() -> None:
    data = _spec()
    del data["projection"]
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(data)


def test_asme_first_angle_is_refused() -> None:
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(_spec(standard="ASME", projection="first_angle"))


def test_asme_third_angle_is_allowed() -> None:
    DrawingSpec.model_validate(_spec(standard="ASME", projection="third_angle"))


def test_unknown_top_level_field_is_refused() -> None:
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(_spec(bogus=1))


def test_unknown_view_field_is_refused() -> None:
    data = _spec()
    data["views"][0]["bogus"] = 1
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(data)


def test_show_hidden_is_required_on_every_view() -> None:
    data = _spec()
    del data["views"][0]["show_hidden"]
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(data)


def test_source_sha256_must_be_64_lowercase_hex() -> None:
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(_spec(source_sha256="B" * 64))
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(_spec(source_sha256="b" * 63))


def test_section_view_needs_base_cut_and_label() -> None:
    views = [
        {
            "id": "front",
            "kind": "orthographic",
            "show_hidden": False,
            "direction": "front",
        },
        {
            "id": "sec_a",
            "kind": "section",
            "show_hidden": False,
            "base_view": "front",
            "label": "A",
            "cut": {"axis": "z", "feature": "hole_1"},
        },
    ]
    spec = DrawingSpec.model_validate(_spec(views=views))
    assert spec.views[1].cut is not None
    assert spec.views[1].cut.axis == "z"

    no_cut = copy.deepcopy(views)
    del no_cut[1]["cut"]
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(_spec(views=no_cut))

    no_label = copy.deepcopy(views)
    del no_label[1]["label"]
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(_spec(views=no_label))


def test_detail_view_needs_anchor_radius_and_scale() -> None:
    views = [
        {
            "id": "front",
            "kind": "orthographic",
            "show_hidden": False,
            "direction": "front",
        },
        {
            "id": "det_b",
            "kind": "detail",
            "show_hidden": False,
            "base_view": "front",
            "label": "B",
            "anchor": "hole_1",
            "radius_mm": 8.0,
            "scale": 5.0,
        },
    ]
    DrawingSpec.model_validate(_spec(views=views))
    for missing in ("anchor", "radius_mm", "scale"):
        bad = copy.deepcopy(views)
        del bad[1][missing]
        with pytest.raises(ValidationError):
            DrawingSpec.model_validate(_spec(views=bad))


def test_section_base_must_exist_and_be_a_plain_view() -> None:
    views = [
        {
            "id": "sec_a",
            "kind": "section",
            "show_hidden": False,
            "base_view": "front",
            "label": "A",
            "cut": {"axis": "z", "feature": "hole_1"},
        },
    ]
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(_spec(views=views))


def test_view_ids_must_be_unique() -> None:
    dup = [
        {
            "id": "front",
            "kind": "orthographic",
            "show_hidden": False,
            "direction": "front",
        },
        {
            "id": "front",
            "kind": "orthographic",
            "show_hidden": False,
            "direction": "top",
        },
    ]
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate(_spec(views=dup))


def test_spec_hash_is_stable_and_changes_with_content() -> None:
    a = DrawingSpec.model_validate(_spec())
    # Same content with the keys written in another order.
    reordered = dict(reversed(list(_spec().items())))
    b = DrawingSpec.model_validate(reordered)
    assert a.spec_hash == b.spec_hash
    assert len(a.spec_hash) == 64
    c = DrawingSpec.model_validate(_spec(projection="third_angle"))
    assert c.spec_hash != a.spec_hash
