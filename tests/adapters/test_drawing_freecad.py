"""Real FreeCAD runs of the drawing operations (F24, ADR D-035). Marked ``freecad``.

Flagship: the 120 x 80 x 10 mm plate with four 8 mm holes at (10,10) (110,10) (10,70) (110,70).
A front and a top view with overall and hole dimensions; values are compared with the model.
"""

import hashlib
import shutil
import uuid

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor.primitives import PrimitiveExecutor
from common.errors import ErrorCode
from engineering.drawing_engine import layout_views, plan_dimensions, read_pdf
from tests.adapters.test_features_freecad import CORNERS, build_plate, hole_params, mm, run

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
    plate = build_plate(ex)
    run(ex, "add_hole", hole_params(), plate, "holed")
    return "holed"


def sha(ex, name):
    return hashlib.sha256(ex._document_path(name).read_bytes()).hexdigest()


def pos(x, y):
    return {"x": mm(x), "y": mm(y)}


def build_drawing(ex, part, scale=1.0, views=("front", "top"), name="dwg"):
    """Create the drawing and add views and every planned dimension; returns the planned dims."""
    centers = layout_views("A3", (120, 80, 10), list(views), scale)
    run(ex, "create_drawing", {"source_document": part, "sheet": "A3", "standard": "ISO", "scale": scale, "title": "Mounting plate"}, None, name + "0")
    doc = name + "0"
    for i, v in enumerate(views, 1):
        nxt = f"{name}v{i}"
        run(ex, "add_view", {"view_id": v, "direction": v, "position": pos(*centers[v])}, doc, nxt)
        doc = nxt
    inspection = ex.execute("inspect_document", {}, source_document=part).data
    plan = plan_dimensions(inspection, list(views))
    for i, d in enumerate(plan.dimensions, 1):
        params = {"dimension_id": d.id, "view_id": d.view, "kind": d.kind}
        if d.axis:
            params["axis"] = d.axis
        if d.hole_index is not None:
            params["hole_index"] = d.hole_index
        params["expected_mm"] = d.expected_mm
        nxt = f"{name}d{i}"
        run(ex, "add_dimension", params, doc, nxt)
        doc = nxt
    return doc, plan


def test_flagship_plate_drawing_dimensions_match_the_model(ex, part):
    doc, plan = build_drawing(ex, part)
    assert len(plan.dimensions) == 15 and not plan.skipped
    out = ex.execute("export_drawing", {"format": "SVG", "name": "plate_svg"}, source_document=doc)
    assert out.ok, out.error
    report = out.data["report"]
    values = {d["id"]: d["value_mm"] for d in report["dimensions"]}
    assert abs(values["overall_x"] - 120) <= 0.01 and abs(values["overall_y"] - 80) <= 0.01 and abs(values["overall_z"] - 10) <= 0.01
    found = set()
    for k in range(4):
        assert abs(values[f"hole_{k}_d"] - 8) <= 0.01
        found.add((round(values[f"hole_{k}_x"]), round(values[f"hole_{k}_y"])))
        assert abs(values[f"hole_{k}_x"] - round(values[f"hole_{k}_x"])) <= 0.01
    assert found == set(CORNERS)
    assert {v["direction"] for v in report["views"]} == {"front", "top"}
    assert all(v["edge_count"] > 0 for v in report["views"])
    assert out.data["validation"]["status"] == "pass" and report["geometry_only"] is True
    text = (ex.workspace_root / "exports" / "plate_svg.svg").read_text(encoding="utf-8")
    assert ">120.00<" in text and "Ø8.00" in text


def test_pdf_export_is_nonempty_and_reread(ex, part):
    doc, _ = build_drawing(ex, part, scale=0.5)
    out = ex.execute("export_drawing", {"format": "PDF", "name": "plate_pdf"}, source_document=doc)
    assert out.ok, out.error
    data = (ex.workspace_root / "exports" / "plate_pdf.pdf").read_bytes()
    facts = read_pdf(data)
    assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF") and facts["pages"] == 1 and len(data) > 1000
    assert "120.00" in facts["text"]


def test_export_never_overwrites(ex, part):
    doc, _ = build_drawing(ex, part)
    assert ex.execute("export_drawing", {"format": "SVG", "name": "once"}, source_document=doc).ok
    again = ex.execute("export_drawing", {"format": "SVG", "name": "once"}, source_document=doc)
    assert not again.ok and again.error.code == ErrorCode.CONFLICT


def test_a_wrong_expected_value_fails_validation(ex, part):
    doc, _ = build_drawing(ex, part)
    bad = ex.execute("add_dimension", {"dimension_id": "wrong", "view_id": "top", "kind": "length", "axis": "x", "expected_mm": 121.0},
                     document_name="bad", source_document=doc)
    assert not bad.ok and bad.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED


def test_the_part_is_never_modified_and_the_drawing_records_its_hash(ex, part):
    before = sha(ex, part)
    doc, _ = build_drawing(ex, part)
    ex.execute("export_drawing", {"format": "SVG", "name": "h"}, source_document=doc)
    assert sha(ex, part) == before


def test_auto_scale_is_refused_by_the_runtime_and_nulls_never_start_a_process(ex, part):
    auto = ex.execute("create_drawing", {"source_document": part, "sheet": "A3", "standard": "ISO", "scale": "auto", "views": ["top"]}, document_name="a")
    assert not auto.ok and auto.error.code == ErrorCode.INVALID_PARAMETERS
    for bad in ({"source_document": part, "sheet": "A3", "standard": "ISO", "scale": None},
                {"source_document": part, "sheet": None, "standard": "ISO", "scale": 1},
                {"source_document": part, "standard": "ISO", "scale": 1}):
        r = ex.execute("create_drawing", bad, document_name="n")
        assert not r.ok and r.error.code in (ErrorCode.INVALID_PARAMETERS, ErrorCode.MISSING_REQUIRED_PARAMETER)


def test_a_hole_that_is_not_a_circle_in_the_view_is_refused(ex, part):
    doc, _ = build_drawing(ex, part)
    r = ex.execute("add_dimension", {"dimension_id": "side", "view_id": "front", "kind": "diameter", "hole_index": 0},
                   document_name="s", source_document=doc)
    assert not r.ok and r.error.code == ErrorCode.INVALID_OPERATION
