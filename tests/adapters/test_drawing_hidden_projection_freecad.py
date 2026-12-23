"""F33 stage (a2), real FreeCAD 1.1.x: projection and hidden lines read back from the saved output.

Each export starts a fresh runtime process that opens the saved .FCStd, so the report and the SVG
are read back from the saved file, never from the process that wrote it.
"""

from __future__ import annotations

import shutil
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor
from engineering.drawing_engine import layout_views, plan_dimensions
from tests.adapters.test_features_freecad import build_plate, hole_params, mm, run

pytestmark = pytest.mark.freecad


@pytest.fixture
def workspace():
    path = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def ex(workspace):
    return PrimitiveExecutor(workspace, timeout_seconds=180)


@pytest.fixture
def part(ex):
    """The flagship plate, 120 x 80 x 10 mm, with its holes (the same part as the F24 tests)."""
    plate = build_plate(ex)
    run(ex, "add_hole", hole_params(), plate, "holed")
    return "holed"


def _pos(x, y):
    return {"x": mm(x), "y": mm(y)}


def _drawing(ex, part, *, projection, show_hidden, name):
    """Create, add the front and top views with ``show_hidden``, then every planned dimension."""
    views = ["front", "top"]
    centers = layout_views("A3", (120, 80, 10), views, 1.0, 5)
    run(
        ex,
        "create_drawing",
        {
            "source_document": part,
            "sheet": "A3",
            "standard": "ISO",
            "projection": projection,
            "scale": 1.0,
        },
        None,
        name + "0",
    )
    doc = name + "0"
    for i, v in enumerate(views, 1):
        nxt = f"{name}v{i}"
        run(
            ex,
            "add_view",
            {
                "view_id": v,
                "direction": v,
                "show_hidden": show_hidden,
                "position": _pos(*centers[v]),
            },
            doc,
            nxt,
        )
        doc = nxt
    inspection = ex.execute("inspect_document", {}, source_document=part).data
    for i, d in enumerate(plan_dimensions(inspection, views).dimensions, 1):
        params = {"dimension_id": d.id, "view_id": d.view, "kind": d.kind}
        if d.axis:
            params["axis"] = d.axis
        if d.hole_index is not None:
            params["hole_index"] = d.hole_index
        params["expected_mm"] = d.expected_mm
        nxt = f"{name}d{i}"
        run(ex, "add_dimension", params, doc, nxt)
        doc = nxt
    return doc


def test_projection_and_hidden_lines_are_read_back_from_the_saved_output(
    ex, part
) -> None:
    doc = _drawing(ex, part, projection="first_angle", show_hidden=True, name="fh")
    out = ex.execute(
        "export_drawing", {"format": "SVG", "name": "fh_svg"}, source_document=doc
    )
    assert out.ok, out.error
    report = out.data["report"]
    assert report["projection"] == "first_angle"
    by_id = {v["id"]: v for v in report["views"]}
    # Four through holes along Z: their bore walls are hidden in the front view.
    assert by_id["front"]["hidden_edge_count"] > 0
    svg = (ex.workspace_root / "exports" / "fh_svg.svg").read_text(encoding="utf-8")
    assert 'id="view_front_hidden"' in svg
    assert 'stroke-dasharray="3 1"' in svg


def test_hidden_lines_are_off_unless_asked_and_the_sheet_has_no_hidden_group(
    ex, part
) -> None:
    doc = _drawing(ex, part, projection="third_angle", show_hidden=False, name="nh")
    out = ex.execute(
        "export_drawing", {"format": "SVG", "name": "nh_svg"}, source_document=doc
    )
    assert out.ok, out.error
    report = out.data["report"]
    assert report["projection"] == "third_angle"
    assert all(v["hidden_edge_count"] == 0 for v in report["views"])
    svg = (ex.workspace_root / "exports" / "nh_svg.svg").read_text(encoding="utf-8")
    assert "_hidden" not in svg
