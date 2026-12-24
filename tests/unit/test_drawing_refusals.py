"""The words of a refused layout (D-065). The machine-readable ``details`` stay as they were."""

from __future__ import annotations

import pytest

from backend.app.services.drawing_layout import _name_placed
from common.errors import CADError, ErrorCode
from engineering.drawing_engine.layout import LayoutError
from engineering.drawing_engine.refusals import layout_refusal, view_names
from tests.unit.test_drawing_build import flagship_spec, source  # noqa: F401


@pytest.mark.parametrize(
    ("ids", "words"),
    [
        (["v_top"], "the top view"),
        (["iso", "v_top"], "the isometric and top views"),
        (["v_front", "v_left", "v_top"], "the front, left and top views"),
        (["v_top", "sec_a"], "the top view and section A"),
        (["det_b"], "detail B"),
        (["ghost"], "the view 'ghost'"),
    ],
)
def test_views_are_named_as_on_the_sheet(source, ids, words) -> None:  # noqa: F811
    assert view_names(ids, flagship_spec(source).views) == words


EDGE = "too close to the edge of the sheet or to its title block or notes."


@pytest.mark.parametrize(
    ("error", "over", "words"),
    [
        (LayoutError("views_overlap", ["iso", "v_top"]), {}, "The isometric and top views overlap. Move one of them, or let the app place it."),
        (LayoutError("view_outside_sheet", ["iso"]), {}, f"The isometric view is {EDGE} Move it, or let the app place it."),
        (LayoutError("view_outside_sheet", ["iso", "sec_a"]), {}, f"The isometric view and section A are {EDGE} Move them, or let the app place them."),
        (LayoutError("view_outside_sheet", ["v_front"], ["v_top"]), {}, "The front view must line up with the top view, and there is no room for it there. Move the top view, or let the app place it."),
        (LayoutError("views_do_not_fit", ["v_top"]), {"layout": {"v_top": (1.0, 1.0)}}, "The top view cannot stay there, because the front, top and side views must line up in the order of the projection. Move it, or let the app place it."),
        (LayoutError("views_do_not_fit", ["v_front", "v_top"]), {"scale": 0.5}, "There is no room for the front and top views on the A3 sheet at scale 1:2. Choose a smaller scale or fewer views."),
        (LayoutError("views_do_not_fit", ["iso"]), {"scale": "auto"}, "There is no room for the isometric view on the A3 sheet at any scale. Choose a larger sheet or fewer views."),
        (LayoutError("unknown_view", ["ghost"]), {}, "The view 'ghost' is not in this drawing, so it cannot have a position."),
    ],
)  # fmt: skip
def test_every_reason_says_what_is_wrong_and_what_to_do(source, error, over, words) -> None:  # noqa: F811  # fmt: skip
    text = layout_refusal(error, flagship_spec(source, **over))
    assert text == words
    assert error.reason not in text


def test_views_placed_before_are_named_and_the_details_have_all(source) -> None:  # noqa: F811
    spec = flagship_spec(source)
    details = {"reason": "views_overlap", "views": ["iso", "v_top"], "sheet": "A3"}
    error = CADError(ErrorCode.INVALID_PARAMETERS, "They overlap.", details=details)
    out = _name_placed(error, spec, {"iso", "v_top"}, {"iso": (1, 1)})
    assert out.message == "They overlap. The app does not move what a person has placed: the top view."  # fmt: skip
    assert out.code == ErrorCode.INVALID_PARAMETERS
    assert out.details == {**details, "placed": ["iso", "v_top"]}
    assert (
        _name_placed(error, spec, {"iso"}, {"iso": (1, 1)}).message == "They overlap."
    )
