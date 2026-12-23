"""F33 Step 4.2: the whole sheet placed automatically, and the scale chosen with everything counted (F33-2D)."""

from __future__ import annotations

import itertools

import pytest

from engineering.drawing_engine import auto_scale
from engineering.drawing_engine.layout import LayoutError
from engineering.drawing_engine.models import STANDARD_SCALES, usable_rect
from engineering.drawing_engine.sheet_layout import (
    CLEAR_MM,
    Room,
    SheetView,
    _size,
    dimension_room,
    isometric_extent,
    layout_sheet,
)
from engineering.drawing_engine.synth import view_edges

PLATE = (120.0, 80.0, 10.0)
FRONT = SheetView("front", "orthographic", "front")
TOP = SheetView("top", "orthographic", "top")
LEFT = SheetView("left", "orthographic", "left")
RIGHT = SheetView("right", "orthographic", "right")
ISO = SheetView("iso", "isometric", "isometric")
SECTION = SheetView("sec_a", "section", "front", "top", toward=(0.0, 1.0))
DETAIL = SheetView("det_b", "detail", "top", "top", anchor_mm=(50, 30), detail_mm=32)
ALL = [FRONT, TOP, LEFT, ISO, SECTION, DETAIL]
DIMS = [
    ("front", "length", "y"), ("top", "length", "x"), ("top", "length", "y"),
    *[("top", "diameter", None)] * 4,
    *[("top", "position", a) for a in "xxxxyyyy"],
    ("sec_a", "depth", "y"),
]  # fmt: skip


def _layout(views=ALL, scale="auto", sheet="A3", size=PLATE, **over):
    args = {"projection": "first_angle", "dimensions": DIMS, "note_count": 2, **over}
    return layout_sheet(sheet, size, views, scale, **args)


def _reserved(result, views, size=PLATE, dims=DIMS):
    rooms = dimension_room(views, dims)
    return {
        v.id: rooms[v.id].around(result.centers[v.id], _size(v, size, result.scale))
        for v in views
    }


@pytest.mark.parametrize("projection", ["first_angle", "third_angle"])
@pytest.mark.parametrize("sheet", ["A4", "A3", "A2", "A1", "A0"])
@pytest.mark.parametrize("size", [PLATE, (30.0, 30.0, 200.0), (900.0, 40.0, 40.0)])
def test_every_reserved_box_is_inside_and_apart(sheet, projection, size) -> None:
    result = _layout(sheet=sheet, projection=projection, size=size)
    boxes = _reserved(result, ALL, size)
    x0, y0, x1, y1 = usable_rect(sheet, 2)
    for vid, b in boxes.items():
        assert b[0] >= x0 - 0.01 and b[1] >= y0 - 0.01, vid
        assert b[2] <= x1 + 0.01 and b[3] <= y1 + 0.01, vid
    for (a, p), (b, q) in itertools.combinations(boxes.items(), 2):
        gap_x = max(p[0] - q[2], q[0] - p[2])
        gap_y = max(p[1] - q[3], q[1] - p[3])
        assert max(gap_x, gap_y) >= CLEAR_MM - 0.01, (a, b)


def test_the_flagship_fits_a3_at_full_size() -> None:
    result = _layout()
    assert result.scale == 1.0
    assert set(result.centers) == {v.id for v in ALL}


@pytest.mark.parametrize("projection", ["first_angle", "third_angle"])
def test_plain_views_follow_the_projection_and_stay_aligned(projection) -> None:
    c = _layout([FRONT, TOP, LEFT], projection=projection).centers
    first = projection == "first_angle"
    assert (c["top"][1] < c["front"][1]) is first
    assert (c["left"][0] > c["front"][0]) is first
    assert c["top"][0] == c["front"][0] and c["left"][1] == c["front"][1]
    right = _layout([FRONT, RIGHT], projection=projection).centers
    assert (right["right"][0] < right["front"][0]) is first


def test_scale_is_the_largest_standard_one_that_fits() -> None:
    chosen = _layout().scale
    larger = STANDARD_SCALES[STANDARD_SCALES.index(chosen) - 1]
    with pytest.raises(LayoutError):
        _layout(scale=larger)


def test_the_scale_counts_what_auto_scale_leaves_out() -> None:
    assert auto_scale("A4", PLATE, ["front", "top"], projection="third_angle") == 1.0
    assert _layout([FRONT, TOP], sheet="A4", dimensions=()).scale == 1.0
    assert _layout([FRONT, TOP], sheet="A4", dimensions=(), note_count=15).scale == 0.5
    assert _layout([FRONT, TOP, ISO], sheet="A4", dimensions=()).scale == 0.5


def test_a_section_goes_where_its_arrows_point_when_that_is_free() -> None:
    up = _layout([TOP, SECTION], scale=1.0, dimensions=()).centers
    assert up["sec_a"][0] == up["top"][0] and up["sec_a"][1] > up["top"][1]
    left = SheetView("sec_a", "section", "right", "top", toward=(-1.0, 0.0))
    c = _layout([TOP, left], scale=1.0, dimensions=()).centers
    assert c["sec_a"][1] == c["top"][1] and c["sec_a"][0] < c["top"][0]


def test_a_section_that_cannot_be_beside_its_base_stays_in_line_with_it() -> None:
    c = _layout().centers  # the front view takes the place above the top view
    assert c["sec_a"][0] == c["top"][0] and c["sec_a"][1] > c["front"][1]


def test_a_detail_goes_near_its_anchor() -> None:
    near = _layout([TOP, DETAIL], dimensions=()).centers
    other = SheetView("det_b", "detail", "top", "top", (0, 0), (-50, -30), 32)
    far = _layout([TOP, other], dimensions=()).centers
    assert near["det_b"][0] > near["top"][0] > far["det_b"][0]


def test_a_persons_position_wins_and_the_rest_moves_around_it() -> None:
    result = _layout(positions={"iso": (110.0, 85.0)}, scale=0.5)
    assert result.centers["iso"] == (110.0, 85.0)
    boxes = _reserved(result, ALL)
    for vid in ("sec_a", "det_b"):
        a, b = boxes[vid], boxes["iso"]
        assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


@pytest.mark.parametrize(
    ("positions", "reason", "ids"),
    [
        ({"iso": (5.0, 5.0)}, "view_outside_sheet", ["iso"]),
        ({"iso": (200.0, 150.0), "top": (200.0, 150.0)}, "views_overlap", ["iso", "top"]),
        ({"ghost": (200.0, 150.0)}, "unknown_view", ["ghost"]),
    ],
)  # fmt: skip
def test_bad_positions_are_refused_by_name(positions, reason, ids) -> None:
    with pytest.raises(LayoutError) as err:
        _layout(positions=positions, scale=1.0)
    assert (err.value.reason, err.value.view_ids) == (reason, ids)


def test_a_fixed_scale_that_does_not_fit_names_the_view() -> None:
    with pytest.raises(LayoutError) as err:
        _layout(sheet="A4", scale=1.0)
    assert err.value.reason == "views_do_not_fit" and err.value.view_ids
    with pytest.raises(LayoutError) as none:
        _layout(size=(1e6, 1e6, 1e6))
    assert none.value.reason == "views_do_not_fit"


def test_the_same_input_gives_the_same_layout() -> None:
    assert _layout() == _layout()
    # Sections come before details and the isometric view, whatever the order they are listed in.
    assert (
        _layout([ISO, DETAIL, SECTION, FRONT, TOP, LEFT]).centers == _layout().centers
    )


def test_room_by_hand() -> None:
    rooms = dimension_room([TOP, SECTION], DIMS)
    # Top: 5 horizontal and 5 vertical dimensions, diameters, and the cut arrows pointing up.
    # Vertical dimensions are 15 mm apart (D-056): 8 + 4 x 15 + 15 for the outermost text.
    assert rooms["top"] == Room(left=83.0, bottom=39.0, right=15.0, top=13.0)
    assert rooms["sec_a"] == Room(left=23.0, bottom=3.0, right=3.0, top=6.0)


def test_isometric_extent_of_the_plate() -> None:
    # 200 / sqrt 2 and 200 / sqrt 6 + 10 * sqrt(2/3): measured on FreeCAD's own view in the flagship.
    assert isometric_extent(PLATE) == pytest.approx((141.421, 89.815), abs=1e-3)


def test_the_mock_draws_the_isometric_view_at_the_same_size() -> None:
    box = {"min": [0, 0, 0], "max": list(PLATE)}
    _, size = view_edges({"body": {"bounding_box_mm": box}}, "isometric", 1.0)
    assert size == pytest.approx(isometric_extent(PLATE))
