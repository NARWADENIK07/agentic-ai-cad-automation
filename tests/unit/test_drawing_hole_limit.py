"""The hole limit of a drawing (D-059): 32 for a new one; one that stores no limit means 16, for ever.

The saved FreeCAD drawing in ``tests/fixtures/drawings/limit16`` is used in
``tests/adapters/test_drawing_hole_limit_freecad.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from cad_adapters.mock import drawing as mock_drawing
from cad_engine.schemas.drawing import CreateDrawingParams
from engineering.drawing_engine import (
    hole_skips,
    plan_grouped_dimensions,
    render_pdf,
    render_svg,
    within_hole_limit,
)
from engineering.drawing_engine.build import build_drawing
from engineering.drawing_engine.models import MAX_HOLES_DIMENSIONED, DrawingModel
from engineering.drawing_engine.plan import plan_like
from engineering.drawing_engine.spec import DrawingSpec
from tests.unit.test_drawing_build import _adapter, flagship_spec
from tests.unit.test_drawing_callouts import OLD, THROUGH, VIEWS, _callouts, _part

FIXTURE = Path(__file__).parents[1] / "fixtures" / "drawings" / "limit16"


def grid(nx: int, ny: int) -> dict:
    """The plate 120 x 80 x 10 with ``nx * ny`` equal through holes of 8 mm, every side measured."""
    dx, dy = 100 / (nx - 1), 60 / (ny - 1)
    return _part(*((10 + dx * i, 10 + dy * j, 8.0, 10.0, THROUGH) for j in range(ny) for i in range(nx)))  # fmt: skip


@pytest.mark.parametrize(("nx", "ny"), [(5, 4), (8, 4)])
def test_a_new_drawing_dimensions_up_to_thirty_two_holes(nx, ny) -> None:
    plan = plan_grouped_dimensions(grid(nx, ny), VIEWS)
    assert _callouts(plan) == [(8.0, nx * ny, list(range(nx * ny)))]
    assert plan.skipped == []


def test_one_hole_more_gives_no_callout_and_says_so() -> None:
    plan = plan_grouped_dimensions(grid(11, 3), VIEWS)
    assert _callouts(plan) == []
    skipped = {s.id: s.reason for s in plan.skipped}
    assert set(skipped) == {"hole_32", "hole_group_0"}
    assert skipped["hole_32"] == "not_dimensioned: more than 32 holes"
    assert "1 more hole(s) like these 32 are beyond the 32 holes" in skipped["hole_group_0"]  # fmt: skip


def test_an_old_drawing_is_planned_from_the_facts_it_was_made_with() -> None:
    """Today's measurement knows more sides. Holes 16 to 19 are hidden from above, which was not known then."""
    today = grid(5, 4)
    for hole in today["body"]["holes"][16:]:
        hole["visible_from"] = ["-z"]
    then = json.loads(json.dumps(today))
    for hole in then["body"]["holes"][16:]:
        del hole["visible_from"]
    old = plan_like(today, VIEWS, grouped=True, limit=16)
    assert old == plan_like(then, VIEWS, grouped=True, limit=16)
    assert "4 more hole(s) like these 16" in old.skipped[-1].reason
    new = plan_like(today, VIEWS, grouped=True, limit=32)
    assert new.skipped != old.skipped and _callouts(new)[0][1] == 16

    cut = within_hole_limit(today, 16)["body"]
    assert cut["holes_truncated"] == {"field": "visible_from", "measured": 16, "total": 20}  # fmt: skip
    assert len(cut["holes"]) == 20 and "visible_from" in today["body"]["holes"][19]
    assert within_hole_limit(today, 32) is today


def test_what_stores_no_limit_means_sixteen() -> None:
    assert DrawingModel.model_validate_json(OLD.read_text("utf-8")).hole_limit == 16
    old = json.loads((FIXTURE / "spec.json").read_text("utf-8"))
    assert "hole_limit" not in old
    spec = DrawingSpec.model_validate(old)
    assert spec.hole_limit == 16
    # The stored hash of an old spec is still its hash; the limit of a new one is part of its hash.
    expected = json.loads((FIXTURE / "expected.json").read_text("utf-8"))
    assert spec.spec_hash == expected["spec_hash"]
    assert spec.model_copy(update={"hole_limit": 32}).spec_hash != spec.spec_hash


@pytest.mark.parametrize("limit", [0, 33, -1, 16.5, "many"])
def test_a_limit_outside_the_range_is_refused(limit) -> None:
    old = json.loads((FIXTURE / "spec.json").read_text("utf-8"))
    with pytest.raises(ValidationError):
        DrawingSpec.model_validate({**old, "hole_limit": limit})
    params = {"source_document": "p", "sheet": "A3", "standard": "ISO", "scale": 1.0, "projection": "first_angle"}  # fmt: skip
    assert CreateDrawingParams.model_validate(params).hole_limit is None
    with pytest.raises(ValidationError):
        CreateDrawingParams.model_validate({**params, "hole_limit": limit})


@pytest.mark.parametrize(
    ("size", "limit", "text"),
    [((5, 4), 32, "20× Ø8"), ((5, 4), 16, None), ((8, 5), 32, None)],
)
def test_the_built_sheet_follows_the_limit_of_its_spec(
    tmp_path, monkeypatch, size, limit, text
) -> None:
    source = tmp_path / "plate.FCStd"
    source.write_bytes(b"the stored revision")
    seen: list[DrawingModel] = []
    monkeypatch.setattr(mock_drawing, "render_svg", lambda m: (seen.append(m), render_svg(m))[1])  # fmt: skip
    views = [{"id": d, "kind": "orthographic", "direction": d, "show_hidden": False} for d in VIEWS]  # fmt: skip
    spec = flagship_spec(source).model_dump(mode="json")
    spec |= {"views": views, "hole_limit": limit, "scale": "auto", "layout": {}}
    result = build_drawing(DrawingSpec.model_validate(spec), _adapter(grid(*size)), source)  # fmt: skip
    model = seen[-1]
    assert model.hole_limit == limit
    checks = {c["id"]: c["status"] for c in result.validation["checks"]}
    assert checks["dimension_labels_clear"] == "pass"
    messages = [w["message"] for w in result.warnings if w["code"] == "DRAWING_OMITS_HOLES"]  # fmt: skip
    if text:
        assert f">{text}<" in render_svg(model) and render_pdf(model)
        assert hole_skips(model) == [] and messages == []
    else:
        last = size[0] * size[1] - 1
        assert f"for at most {limit} holes." in messages[0] and f"Ids: hole_{limit} to hole_{last}, " in messages[0]  # fmt: skip
        assert "× Ø" not in render_svg(model)


def test_the_runtime_measures_as_many_sides_as_a_new_drawing_dimensions() -> None:
    """The runtime cannot import the app, so it holds the number a second time."""
    from cad_engine.runtime import freecad_runtime

    assert freecad_runtime._SIDES_MAX_HOLES == MAX_HOLES_DIMENSIONED == 32
