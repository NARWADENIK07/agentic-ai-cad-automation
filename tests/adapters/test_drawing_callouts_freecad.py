"""Grouped hole callouts on real FreeCAD (D-056): every hole of a group is measured in the part and in the view."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from cad_adapters.base import AdapterConfig
from cad_adapters.freecad.adapter import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from engineering.drawing_engine import read_pdf
from engineering.drawing_engine.build import build_drawing
from engineering.drawing_engine.dxf import plain_text, read_dxf
from engineering.drawing_engine.pdf import pdf_text
from engineering.drawing_engine.spec import DrawingSpec
from engineering.drawing_intake.parse import _DIM
from scripts.flagship_drawing import _workspace, build_part, flagship_spec
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_features_freecad import mm, run
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad

# Plate 120 x 80 x 10: four Ø8 through, one Ø6 through, one Ø8 blind from the top, one Ø8 blind from below.
MIXED = (
    "box(120, 80, 10)"
    + "".join(f".cut(cyl(4, 10, V({x}, {y}, 0)))" for x in (10, 110) for y in (10, 70))
    + ".cut(cyl(3, 10, V(60, 40, 0))).cut(cyl(4, 5, V(60, 20, 5))).cut(cyl(4, 5, V(60, 60, 0)))"
)


def _sheet(ex, standard: str) -> str:  # noqa: F811
    sheet = {
        "source_document": "part", "sheet": "A3", "standard": standard,
        "projection": "third_angle", "scale": 1.0,
    }  # fmt: skip
    run(ex, "create_drawing", sheet, None, f"{standard}0")
    view = {"view_id": "top", "direction": "top", "show_hidden": False,
            "position": {"x": mm(200), "y": mm(170)}}  # fmt: skip
    run(ex, "add_view", view, f"{standard}0", f"{standard}1")
    return f"{standard}1"


def _add(ex, doc: str, target: str, **over):  # noqa: F811
    params = {"dimension_id": target.lower(), "view_id": "top", "kind": "diameter"}
    return ex.execute("add_dimension", params | over, document_name=target, source_document=doc)  # fmt: skip


def test_a_group_is_measured_and_a_hole_that_does_not_belong_is_refused(ex) -> None:  # noqa: F811
    holes = _solid(ex, "part", MIXED)
    at = {tuple(round(c) for c in h["center_mm"][:2]): k for k, h in enumerate(holes)}
    corners = [at[p] for p in ((10, 10), (10, 70), (110, 10), (110, 70))]
    doc = _sheet(ex, "ISO")

    good = _add(ex, doc, "g", hole_indexes=corners, expected_mm=8.0)
    assert good.ok, good.error
    assert good.data["dimension"]["count"] == 4
    assert good.data["dimension"]["value_mm"] == pytest.approx(8, abs=0.01)
    row = _add(ex, doc, "r", kind="position", axis="y", hole_indexes=[corners[0], corners[2]])  # fmt: skip
    assert row.ok and row.data["dimension"]["value_mm"] == pytest.approx(10, abs=0.01)

    for name, extra, reason in (
        ("a", at[60, 40], "holes_differ"),  # Ø6
        ("b", at[60, 20], "holes_differ"),  # blind, 5 deep
        ("c", at[60, 60], "hole_not_visible"),  # from below
    ):
        out = _add(ex, doc, name, hole_indexes=[*corners, extra])
        assert not out.ok and out.error.details["reason"] == reason, out.error
        assert out.error.details["hole_index"] == extra
    out = _add(ex, doc, "e", kind="position", axis="y", hole_indexes=corners[:2])
    assert not out.ok and out.error.details["what"] == "position_mm"
    assert not _add(ex, doc, "f", hole_indexes=[corners[0], 99]).ok


def test_an_inspection_says_which_holes_were_not_fully_measured(ex) -> None:  # noqa: F811
    """40 holes: all are listed; the side that sees a hole is measured for 32 of them (D-059)."""
    grid = "".join(
        f".cut(cyl(2, 10, V({x}, {y}, 0)))" for x in range(10, 110, 10) for y in range(10, 50, 10)
    )  # fmt: skip
    holes = _solid(ex, "part", f"box(120, 80, 10){grid}")
    assert len(holes) == 40 and all(h["depth_mm"] == 10 for h in holes)
    assert [("visible_from" in h) for h in holes] == [True] * 32 + [False] * 8
    body = ex.execute("inspect_shape", {}, source_document="part").data["body"]
    assert body["holes_truncated"] == {
        "field": "visible_from",
        "measured": 32,
        "total": 40,
    }
    _solid(ex, "few", MIXED)
    few = ex.execute("inspect_shape", {}, source_document="few").data["body"]
    assert "holes_truncated" not in few


@pytest.mark.parametrize(("standard", "text"), [("ISO", "4× Ø8"), ("ASME", "4X Ø8")])
def test_every_export_of_the_flagship_shows_one_callout_for_four_holes(
    standard, text
) -> None:
    with _workspace() as parts, _workspace() as folder:
        ex = PrimitiveExecutor(parts, timeout_seconds=180)  # noqa: F811
        part = build_part(ex)
        source = ex.workspace_root / "documents" / f"{part}.FCStd"
        holes = ex.execute("inspect_shape", {}, source_document=part).data["body"]["holes"]  # fmt: skip
        spec = flagship_spec(source, holes).model_dump(mode="json")
        spec |= {"standard": standard, "projection": "third_angle"}
        cad = FreeCADAdapter(executor=PrimitiveExecutor(folder, timeout_seconds=60))
        assert cad.connect(AdapterConfig(workspace_root=folder)).ok
        result = build_drawing(DrawingSpec.model_validate(spec), cad, source)
        assert result.validation["status"] == "pass", result.validation
        drawn = result.report["dimensions"]
        (callout,) = [d for d in drawn if d["kind"] == "diameter"]
        assert (callout["text"], callout["count"]) == (text, 4)
        places = [(d["id"][-1], round(d["value_mm"], 2)) for d in drawn if d["kind"] == "position"]  # fmt: skip
        assert sorted(places) == [("x", 10), ("x", 110), ("y", 10), ("y", 70)]

        svg = Path(str(result.preview_file)).read_text(encoding="utf-8")
        assert svg.count(f">{text}<") == 1
        found = _DIM.match(re.search(r">(\d+[×X] [^<]*)<", svg)[1])
        assert found and (found["count"], found["num"]) == ("4", "8")  # as F25 reads it
        for fmt in ("PDF", "DXF", "FCStd"):
            params = {"format": fmt, "name": f"out_{fmt.lower()}"}
            out = cad._executor.execute("export_drawing", params, source_document=result.document)  # fmt: skip
            if (
                fmt == "FCStd" and not out.ok
            ):  # the native file is the stored document itself
                assert Path(result.native_file).is_file()
                continue
            assert out.ok, out.error
            data = Path(out.data["file"]).read_bytes()
            if fmt == "PDF":
                assert pdf_text(text) in read_pdf(data)["text"]
            if fmt == "DXF":
                texts = read_dxf(data).texts
                assert text in [plain_text(t) for t in texts]
                assert all(t.isascii() for t in texts if plain_text(t) == text)
