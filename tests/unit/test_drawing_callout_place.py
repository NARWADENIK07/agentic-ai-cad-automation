"""Hole callouts outside the part and the stricter label check (layout rules 2, D-060)."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

import pytest
from pydantic import ValidationError

from cad_adapters.mock import drawing as mock_drawing
from cad_engine.schemas.drawing import CreateDrawingParams
from engineering.drawing_engine import primitives, render_svg
from engineering.drawing_engine.build import build_drawing
from engineering.drawing_engine.callouts import place_outside
from engineering.drawing_engine.labels import box_hits_line, boxes_meet, text_box
from engineering.drawing_engine.models import DrawingModel
from engineering.drawing_engine.primitives import build_primitives, callout_places
from engineering.drawing_engine.spec import DrawingSpec
from engineering.drawing_engine.verify import label_checks
from tests.unit.test_drawing_build import _adapter, flagship_spec
from tests.unit.test_drawing_callouts import OLD, THROUGH, _part
from tests.unit.test_drawing_hole_limit import grid

RULES1 = Path(__file__).parents[1] / "fixtures" / "drawings" / "rules1"
PLAIN = [
    {"id": d, "kind": "isometric" if d == "isometric" else "orthographic", "direction": d, "show_hidden": False}
    for d in ("front", "top", "left", "isometric")
]  # fmt: skip


@pytest.fixture
def draw(tmp_path, monkeypatch):
    """Build a sheet on the mock; returns ``(result, model of the preview)``."""
    source = tmp_path / "plate.FCStd"
    source.write_bytes(b"the stored revision")
    seen: list[DrawingModel] = []
    monkeypatch.setattr(mock_drawing, "render_svg", lambda m: (seen.append(m), render_svg(m))[1])  # fmt: skip

    def run(part=None, **over):
        spec = {**flagship_spec(source).model_dump(mode="json"), "hole_limit": 32, "layout_rules": 2, **over}  # fmt: skip
        result = build_drawing(DrawingSpec.model_validate(spec), _adapter(part), source)
        return result, seen[-1]

    return run


def labels_check(result) -> dict:
    (check,) = [c for c in result.validation["checks"] if c["id"] == "dimension_labels_clear"]  # fmt: skip
    return check


def callouts_are_outside(model: DrawingModel) -> list[str]:
    """Assert what the owner asked for, straight from the drawn lines and texts. Returns the callout texts."""
    out = build_primitives(model)
    views = {v.id: v for v in model.views}
    boxes = {id(t): text_box(t.x, t.y, t.text, t.size_mm, t.anchor) for t in out.texts}
    texts = []
    for d in (d for d in model.dimensions if d.kind == "diameter"):
        group, v = f"dim_{d.id}", views[d.view]
        (text,) = [t for t in out.texts if t.group == group]
        box, bounds = boxes[id(text)], v.sheet_bounds()
        assert not boxes_meet(box, (*bounds.min, *bounds.max)), "inside the part"
        for line in out.lines:
            if line.group != group:
                assert not box_hits_line(box, line.points), (d.id, line.group)
        for other in out.texts:
            if other is not text:
                assert not boxes_meet(box, boxes[id(other)]), (d.id, other.text)
        # The leader starts on the rim of the callout's first hole and ends at the text.
        rim, end = next(ln.points for ln in out.lines if ln.group == group)
        center = [c + p * v.scale for c, p in zip(v.center_mm, d.p1)]
        assert math.dist(rim, center) == pytest.approx(d.value_mm / 2 * v.scale, abs=1e-6)  # fmt: skip
        assert box[0] - 2 <= end[0] <= box[2] + 2 and box[1] <= end[1] <= box[3]
        for mark in v.center_marks:  # and passes through no other hole
            at = [c + p * v.scale for c, p in zip(v.center_mm, mark.center)]
            if math.dist(at, center) > 0.01:
                assert _distance(at, rim, end) > mark.radius_mm * v.scale
        texts.append(text.text)
    return texts


def _distance(p, a, b) -> float:
    t = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / math.dist(a, b) ** 2  # fmt: skip
    t = min(1.0, max(0.0, t))
    return math.dist(p, (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))


# ---- the sheets the owner named --------------------------------------------------------------
@pytest.mark.parametrize(
    ("part", "over", "texts"),
    [
        (None, {}, ["4× Ø8"]),
        (None, {"standard": "ASME", "projection": "third_angle"}, ["4X Ø8"]),
        (None, {"scale": 0.5, "views": PLAIN}, ["4× Ø8"]),
        (grid(5, 4), {"views": PLAIN}, ["20× Ø8"]),
        (grid(8, 4), {"views": PLAIN}, ["32× Ø8"]),
        (grid(8, 5), {"views": PLAIN}, []),
    ],
)
def test_the_callout_stands_outside_with_a_leader(draw, part, over, texts) -> None:
    result, model = draw(part, **over)
    assert model.layout_rules == 2
    assert callouts_are_outside(model) == texts
    assert labels_check(result)["status"] == "pass"
    omitted = [w for w in result.warnings if w["code"] == "DRAWING_OMITS_HOLES"]
    assert bool(omitted) is (texts == [])


@pytest.mark.parametrize("seed", range(12))
def test_scattered_holes_of_several_sizes_are_clear_or_reported(draw, seed) -> None:
    rnd = random.Random(seed)
    spots = rnd.sample([(x, y) for x in range(8, 113, 13) for y in range(8, 73, 13)], 8)
    sizes = (3.0, 4.5, 6.0, 7.25)
    part = _part(*((x, y, rnd.choice(sizes), 10.0, THROUGH) for x, y in spots))
    result, model = draw(part, views=PLAIN, sheet="A2", scale=1.0)
    count = len({h["diameter_mm"] for h in part["body"]["holes"]})
    assert len([d for d in model.dimensions if d.kind == "diameter"]) == count
    clashes = [c for c in labels_check(result)["measured"] if c[0].endswith("_d")]
    if clashes == []:
        out = build_primitives(model)
        for t in out.texts:
            if t.group.startswith("dim_") and t.group.endswith("_d"):
                v = next(v for v in model.views if v.direction == "top")
                b = v.sheet_bounds()
                box = text_box(t.x, t.y, t.text, t.size_mm, t.anchor)
                assert not boxes_meet(box, (*b.min, *b.max))
    else:
        assert labels_check(result)["status"] == "warn"


def test_the_layout_keeps_room_for_a_long_callout(draw) -> None:
    """``12× Ø10.25`` is wider than the 15 mm a view had right of it."""
    holes = [(10 + 20 * i, 15 + 25 * j, 10.25, 10.0, THROUGH) for i in range(6) for j in range(2)]  # fmt: skip
    result, model = draw(_part(*holes), views=PLAIN)
    assert callouts_are_outside(model) == ["12× Ø10.25"]
    assert result.layout.rooms["top"].right > 15.0


def test_the_same_model_always_gives_the_same_sheet(draw) -> None:
    _, model = draw()
    assert render_svg(model) == render_svg(model.model_copy(deep=True))


def test_no_clear_place_is_none_and_the_leader_avoids_holes() -> None:
    view = (0.0, 0.0, 100.0, 50.0)
    wall = [((100.5, -500.0), (100.5, 500.0)), ((-500.0, 50.5), (500.0, 50.5)), ((-0.5, -500.0), (-0.5, 500.0))]  # fmt: skip
    common = {"view": view, "area": (-60, -60, 160, 110), "texts": [], "others": []}
    free = place_outside("4× Ø8", 3.5, (50, 25), 4, lines=[], crossable=[], **common)
    assert free is not None
    # Something solid all around, too wide to pass a text by.
    bars = [((x, -500.0), (x, 500.0)) for x in (*range(101, 160, 3), *range(-60, 0, 3))]
    bars += [((-500.0, y), (500.0, y)) for y in range(51, 110, 2)]
    assert place_outside("4× Ø8", 3.5, (50, 25), 4, lines=bars, crossable=wall, **common) is None  # fmt: skip
    # A hole in the straight way out: the leader goes round it.
    square = ((70.0, 20.0), (80.0, 20.0), (80.0, 34.0), (70.0, 34.0), (70.0, 20.0))
    found = place_outside("4× Ø8", 3.5, (50, 25), 4, lines=[], crossable=[square], **common)  # fmt: skip
    assert found is not None and not box_hits_line((70, 20, 80, 34), found.leader)


# ---- the check -------------------------------------------------------------------------------
def test_the_check_sees_a_text_on_a_hole_only_with_the_new_rules(draw) -> None:
    """The 20-hole plate in its old look: the text beside the first hole touches the next one."""
    result, old = draw(grid(5, 4), views=PLAIN, layout_rules=1)
    assert labels_check(result)["status"] == "pass"  # as before D-060
    svg = render_svg(old).encode()
    (check,) = label_checks(svg, old.model_copy(update={"layout_rules": 2}))
    assert check["status"] == "warn"  # never a failure
    assert check["measured"] == [["dim_hole_group_0_d", "view_top"]]


def test_a_callout_without_a_clear_place_is_reported(draw, monkeypatch) -> None:
    """It stays beside its hole; here that is on the edge of the part."""
    monkeypatch.setattr(primitives, "place_outside", lambda *a, **k: None)
    part = _part((106, 40, 8.0, 10.0, THROUGH))
    result, _ = draw(part, views=PLAIN)
    assert labels_check(result)["status"] == result.validation["status"] == "warn"
    assert ["dim_hole_group_0_d", "view_top"] in labels_check(result)["measured"]


# ---- old drawings, and what is stored ---------------------------------------------------------
def test_what_stores_no_layout_rules_means_the_old_look() -> None:
    assert DrawingModel.model_validate_json(OLD.read_text("utf-8")).layout_rules == 1
    for name in ("plate20", "flagship"):
        old = json.loads((RULES1 / name / "spec.json").read_text("utf-8"))
        expected = json.loads((RULES1 / name / "expected.json").read_text("utf-8"))
        spec = DrawingSpec.model_validate(old)
        assert "layout_rules" not in old and spec.layout_rules == 1
        assert spec.spec_hash == expected["spec_hash"]
        assert spec.model_copy(update={"layout_rules": 2}).spec_hash != spec.spec_hash


@pytest.mark.parametrize("rules", [0, 3, 1.5, "new"])
def test_unknown_layout_rules_are_refused(rules) -> None:
    old = json.loads((RULES1 / "plate20" / "spec.json").read_text("utf-8"))
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate({**old, "layout_rules": rules})
    params = {"source_document": "p", "sheet": "A3", "standard": "ISO", "scale": 1.0, "projection": "first_angle"}  # fmt: skip
    with pytest.raises(ValidationError):
        CreateDrawingParams.model_validate({**params, "layout_rules": rules})


def test_the_places_for_the_dxf_are_those_of_the_sheet(draw) -> None:
    _, model = draw()
    (place,) = callout_places(model).values()
    out = build_primitives(model)
    (text,) = [t for t in out.texts if t.group == "dim_hole_group_0_d"]
    top = next(v for v in model.views if v.direction == "top")
    box = text_box(text.x, text.y, text.text, text.size_mm, text.anchor)
    middle = (box[0] + box[2]) / 2 - top.center_mm[0], text.y - top.center_mm[1]
    assert place["text"] == pytest.approx(middle, abs=1e-3)
    assert len(place["lines"]) == 3  # the leader and the two strokes of its arrow
