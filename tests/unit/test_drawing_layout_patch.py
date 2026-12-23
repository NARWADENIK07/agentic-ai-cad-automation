"""F33 Step 4 part 6: ``LayoutPatch`` and what it makes of a ``DrawingSpec`` (no CAD, no database)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from common.errors import CADError, ErrorCode
from engineering.drawing_engine.build import plan_sheet
from engineering.drawing_engine.layout_patch import LayoutPatch, apply_patch
from engineering.drawing_engine.models import STANDARD_SCALES
from engineering.drawing_engine.titleblock import MAX_NOTE_LENGTH, MAX_NOTES
from tests.unit.test_drawing_build import _plate, flagship_spec, source  # noqa: F401

BASE = "rev_" + "1" * 32


@pytest.fixture
def drawn(source):  # noqa: F811
    """The flagship spec (scale ``auto``), and the scale and centers it was drawn with."""
    spec = flagship_spec(source)
    layout = plan_sheet(spec, _plate()).layout
    return spec, layout


def change(drawn, known=None, **patch):
    spec, layout = drawn
    return apply_patch(
        spec,
        LayoutPatch(base_revision_id=BASE, **patch),
        drawn_scale=layout.scale,
        drawn_centers=layout.centers,
        known_views=known or {v.id: v for v in spec.views},
    )


def refused(call, reason: str) -> str:
    with pytest.raises(CADError) as err:
        call()
    assert err.value.code == ErrorCode.INVALID_PARAMETERS
    assert err.value.details["reason"] == reason
    return err.value.message


# ---- bounds of the patch itself ----


@pytest.mark.parametrize("scale", STANDARD_SCALES)
def test_every_standard_scale_is_accepted(scale) -> None:
    assert LayoutPatch(base_revision_id=BASE, scale=scale).scale == scale


@pytest.mark.parametrize(
    "scale", [0, -1, 0.3, 1.5, 3, 0.501, 100, "auto", float("nan"), float("inf")]
)
def test_any_other_scale_is_refused(scale) -> None:
    with pytest.raises(ValidationError):
        LayoutPatch(base_revision_id=BASE, scale=scale)


def test_note_count_and_length_are_capped() -> None:
    longest = ["n" * MAX_NOTE_LENGTH] * MAX_NOTES
    assert LayoutPatch(base_revision_id=BASE, notes=longest).notes == longest
    for notes in (["n"] * (MAX_NOTES + 1), ["n" * (MAX_NOTE_LENGTH + 1)]):
        with pytest.raises(ValidationError):
            LayoutPatch(base_revision_id=BASE, notes=notes)


@pytest.mark.parametrize(
    "bad",
    [
        {"positions": {"v_top": [float("nan"), 1]}},
        {"positions": {"v_top": [float("inf"), 1]}},
        {"positions": {"v_top": [1]}},
        {"positions": {"../x": [1, 1]}},
        {"positions": {f"v{k}": [1, 1] for k in range(13)}},
        {"visible": {"v_top": "no"}},
        {"title_block": {"title": "t" * 121}},
        {"sheet": "A2"},
        {"template": "/etc/passwd"},
        {"source_revision_id": BASE},
    ],
)
def test_other_things_a_patch_cannot_say(bad) -> None:
    with pytest.raises(ValidationError):
        LayoutPatch(base_revision_id=BASE, **bad)


# ---- applying it ----


def test_moving_one_view_leaves_everything_else_as_drawn(drawn) -> None:
    spec, layout = drawn
    x, y = layout.centers["iso"]
    new = change(drawn, positions={"iso": [x - 5, y]})
    assert (
        new.scale == layout.scale
    )  # no longer "auto": hiding or moving never rescales
    assert new.layout == {**layout.centers, "iso": (x - 5, y)}
    same = {"scale", "layout"}
    assert new.model_dump(exclude=same) == spec.model_dump(exclude=same)
    assert plan_sheet(new, _plate()).layout.centers == new.layout


@pytest.mark.parametrize("center", [[-50, 100], [5, 5], [419, 150], [200, 290], [1e9, 0]])  # fmt: skip
def test_a_position_outside_the_sheet_is_refused_and_never_clamped(drawn, center) -> None:  # fmt: skip
    new = change(drawn, positions={"iso": center})
    assert new.layout["iso"] == tuple(center)  # carried as asked
    message = refused(lambda: plan_sheet(new, _plate()), "view_outside_sheet")
    assert "iso" in message


def test_overlapping_views_are_refused(drawn) -> None:
    _, layout = drawn
    new = change(drawn, positions={"iso": layout.centers["v_top"]})
    message = refused(lambda: plan_sheet(new, _plate()), "views_overlap")
    assert "iso" in message and "v_top" in message


def test_null_lets_the_app_place_the_view(drawn) -> None:
    _, layout = drawn
    x, y = layout.centers["iso"]
    moved = change(drawn, positions={"iso": [x - 5, y]})
    back = change((moved, plan_sheet(moved, _plate()).layout), positions={"iso": None})
    assert "iso" not in back.layout
    assert plan_sheet(back, _plate()).layout.centers["iso"] == (x, y)


def test_a_new_scale_places_the_views_again(drawn) -> None:
    new = change(drawn, scale=0.5, positions={"iso": [350, 200]})
    assert new.scale == 0.5 and new.layout == {"iso": (350, 200)}
    assert plan_sheet(new, _plate()).layout.scale == 0.5


def test_hiding_and_showing(drawn) -> None:
    spec, layout = drawn
    hidden = change(drawn, visible={"iso": False, "sec_a": False})
    assert [v.id for v in hidden.views] == ["v_front", "v_top", "v_left", "det_b"]
    assert set(hidden.layout) == {v.id for v in hidden.views}
    now = (hidden, plan_sheet(hidden, _plate()).layout)
    assert now[1].scale == layout.scale  # more room does not enlarge the drawing
    shown = change(now, known={v.id: v for v in spec.views}, visible={"sec_a": True})
    assert shown.views[-1] == next(v for v in spec.views if v.id == "sec_a")


def test_at_least_one_view_stays_visible(drawn) -> None:
    everything = {v.id: False for v in drawn[0].views}
    refused(lambda: change(drawn, visible=everything), "no_visible_view")
    one = change(drawn, visible={k: v for k, v in everything.items() if k != "v_top"})
    assert [v.id for v in one.views] == ["v_top"]


def test_what_cannot_be_applied(drawn) -> None:
    refused(lambda: change(drawn, visible={"v_top": False}), "base_view_hidden")
    refused(lambda: change(drawn, visible={"nothing": True}), "unknown_view")
    refused(lambda: change(drawn, positions={"nothing": [1, 1]}), "unknown_view")
    refused(
        lambda: change(drawn, visible={"iso": False}, positions={"iso": [1, 1]}),
        "unknown_view",
    )
    refused(lambda: change(drawn), "no_change")
    refused(
        lambda: change(drawn, scale=1.0, notes=drawn[0].notes, visible={"iso": True}),
        "no_change",
    )


def test_title_fields_are_merged_and_notes_replaced(drawn) -> None:
    new = change(drawn, title_block={"revision": "B", "material": "S235"}, notes=["One."])  # fmt: skip
    assert new.title_block == {**drawn[0].title_block, "revision": "B", "material": "S235"}  # fmt: skip
    assert new.notes == ["One."]
    layout = plan_sheet(new, _plate()).layout
    cleared = change((new, layout), title_block={"material": " "}, notes=[])
    assert "material" not in cleared.title_block and cleared.notes == []
