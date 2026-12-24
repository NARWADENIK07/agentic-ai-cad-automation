"""Texts of TechDraw's DXF where the sheet has them, on real FreeCAD (layout rules 3, D-061).

``tests/fixtures/drawings/rules2`` was made by commit 81713d4 on FreeCAD 1.1.4 with layout rules 2: a plate with 20
holes and the flagship, each with its part, saved drawing, spec and what the exports were.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from engineering.drawing_engine.build import build_drawing
from engineering.drawing_engine.dxf import read_texts, text_places
from engineering.drawing_engine.labels import box_hits_line, boxes_meet
from engineering.drawing_engine.primitives import build_primitives
from engineering.drawing_engine.spec import DrawingSpec
from tests.adapters.test_drawing_callout_place_freecad import _entities
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_drawing_hole_limit_freecad import _export, _sha, cad  # noqa: F401
from tests.unit.test_drawing_dxf_text import dxf_box, overlaps

pytestmark = pytest.mark.freecad

RULES2 = Path(__file__).parents[1] / "fixtures" / "drawings" / "rules2"
NAMES = ("plate20", "flagship")


def _json(name: str, file: str) -> dict:
    return json.loads((RULES2 / name / file).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", NAMES)
def test_a_rules_2_drawing_exports_as_before(ex, name) -> None:  # noqa: F811
    expected, spec = _json(name, "expected.json"), _json(name, "spec.json")
    documents = ex.workspace_root / "documents"
    documents.mkdir(exist_ok=True)
    shutil.copy(RULES2 / name / "drawing.FCStd", documents / "old.FCStd")
    shutil.copy(RULES2 / name / "part.FCStd", documents / f"{spec['source_document']}.FCStd")  # fmt: skip
    for fmt in ("SVG", "PDF", "DXF"):
        out = ex.execute("export_drawing", {"format": fmt, "name": f"o_{fmt.lower()}"}, source_document="old")  # fmt: skip
        assert out.ok, out.error
        assert _sha(out.data["file"]) == expected["sha256"][fmt], fmt
        # The file is as before; the warning is about the file, so an old drawing has it too (D-062).
        codes = [w.code for w in out.warnings]
        assert ("DXF_OMITS_VIEW_GRAPHICS" in codes) == (fmt == "DXF")
        ids = [c["id"] for c in out.data["validation"]["checks"]]
        assert "dxf_text_places" not in ids


@pytest.mark.parametrize(
    ("name", "over"),
    [
        ("plate20", {}),
        ("flagship", {}),
        ("flagship", {"scale": 0.5}),
        ("flagship", {"standard": "ASME", "projection": "third_angle"}),
    ],
)
def test_every_text_of_the_dxf_is_where_the_sheet_has_it(cad, name, over) -> None:  # noqa: F811
    spec = {**_json(name, "spec.json"), "layout_rules": 3, "layout": {}, **over}
    models = []
    with pytest.MonkeyPatch.context() as patch:
        from cad_engine.executor import primitives

        real = primitives.render_svg
        patch.setattr(primitives, "render_svg", lambda m: (models.append(m), real(m))[1])  # fmt: skip
        result = build_drawing(DrawingSpec.model_validate(spec), cad, RULES2 / name / "part.FCStd")  # fmt: skip
        model = models[-1]
        native = _sha(Path(result.native_file))
        dxf = _export(cad, result.document, "DXF")
    checks = {c["id"]: c["status"] for c in dxf.data["validation"]["checks"]}
    assert checks["dxf_text_places"] == checks["dimension_labels_clear"] == "pass"
    assert dxf.data["validation"]["status"] == "pass"
    data = Path(dxf.data["file"]).read_bytes()
    texts, line_points = read_texts(data)

    # Positions, against the sheet that was drawn.
    places = text_places(model)
    assert sorted(t.layer for t in texts) == sorted(places)
    for t in texts:
        p = places[t.layer]
        assert (t.x, t.y, t.height) == pytest.approx((p.x, p.y, p.height), abs=1e-3)

    # No text on another one, on the part, or on a dimension line.
    assert overlaps(texts) == []
    drawn = build_primitives(model)
    for t in texts:
        for line in drawn.lines:
            if line.group.startswith("view_"):
                assert not box_hits_line(dxf_box(t), line.points), (t.layer, line.group)
        for v in model.views:
            b = v.sheet_bounds()
            assert not boxes_meet(dxf_box(t), (*b.min, *b.max)), (t.layer, v.id)
    for e in _entities(data):
        if e[0] == "LINE" and e.get(8, "").startswith("dim_"):
            ends = [(float(e[10]), float(e[20])), (float(e[11]), float(e[21]))]
            for t in texts:
                assert not box_hits_line(dxf_box(t), ends), (t.layer, e[8])

    # Values: what the file says is what the part measures, still as DIMENSION entities.
    sizes = {f"dim_{d.id}": d for d in model.dimensions if d.kind != "position"}
    assert set(line_points) == set(sizes)
    for t in texts:
        if t.layer in sizes:
            number = re.search(r"[\d.]+$", t.text)
            assert float(number[0]) == pytest.approx(sizes[t.layer].value_mm, abs=0.01)
            count = sizes[t.layer].count or 1
            assert t.text.startswith(str(count)) if count > 1 else t.text == number[0]
    assert _sha(Path(result.native_file)) == native  # an export changes no drawing


@pytest.mark.parametrize("name", NAMES)
def test_the_sheet_and_its_pdf_do_not_change_with_rules_3(cad, name) -> None:  # noqa: F811
    spec = {**_json(name, "spec.json"), "layout_rules": 3}
    result = build_drawing(DrawingSpec.model_validate(spec), cad, RULES2 / name / "part.FCStd")  # fmt: skip
    expected = _json(name, "expected.json")["sha256"]
    assert result.preview_sha256 == expected["SVG"]
    assert _sha(_export(cad, result.document, "PDF").data["file"]) == expected["PDF"]


@pytest.mark.parametrize("name", NAMES)
def test_the_dxf_warnings_name_everything_the_file_lacks(cad, name) -> None:  # noqa: F811
    """D-062. What is missing is read from the saved DXF and SVG of real FreeCAD, not from the warning's own list."""
    spec = {**_json(name, "spec.json"), "layout_rules": 3, "layout": {}}
    result = build_drawing(DrawingSpec.model_validate(spec), cad, RULES2 / name / "part.FCStd")  # fmt: skip
    out = _export(cad, result.document, "DXF")
    svg = Path(_export(cad, result.document, "SVG").data["file"]).read_text("utf-8")
    messages = {w.code: w.message for w in out.warnings}
    expected = {
        "DXF_OMITS_DIMENSIONS",
        "DXF_OMITS_TITLE_BLOCK",
        "DXF_OMITS_CENTER_MARKS",
        "DXF_OMITS_VIEW_GRAPHICS",
    }
    if name == "flagship":  # its front and left views show hidden edges
        expected.add("DXF_HIDDEN_EDGES_SOLID")
    assert expected == set(messages)
    said = messages["DXF_OMITS_VIEW_GRAPHICS"]
    omitted = out.data["report"]["dxf_omitted_view_graphics"]

    data = Path(out.data["file"]).read_bytes()
    entities = _entities(data)
    assert not [e for e in entities if e[0] == "HATCH"]
    layers = {e.get(8, "") for e in entities}
    texts = {t.text for t in read_texts(data)[0]}
    groups = {
        "label": r'<g id="view_([a-z0-9_]+)">(?:(?!</g>).)*<text',
        "hatch": r'<g id="hatch_([a-z0-9_]+)_outline"',
        "cut_line": r'<g id="cutline_([a-z0-9_]+)"',
        "detail_circle": r'<g id="detailcircle_([a-z0-9_]+)"',
    }
    for what, pattern in groups.items():
        on_sheet = re.findall(pattern, svg, re.DOTALL)
        assert len([o for o in omitted if o.endswith(f":{what}")]) == len(on_sheet)
    assert not any(x.startswith(("hatch", "cutline", "detailcircle")) for x in layers)
    assert not texts & {"FRONT", "TOP", "LEFT", "ISOMETRIC", "A-A", "A", "B"}
    assert "view labels" in said
    for words in ("section hatch", "cutting-plane line", "detail circle"):
        assert (words in said) == (name == "flagship"), words


@pytest.mark.parametrize(
    ("shown_in", "solid"),
    [
        (("front", "left"), ["front", "left"]),
        ((), []),
        (("front",), ["front"]),  # only the view that has them is named
        (("top",), ["top"]),  # the outline of the underside
    ],
)
def test_the_dxf_warns_of_hidden_edges(cad, shown_in, solid) -> None:  # noqa: F811
    """D-063. The number of lines in the saved DXF is compared with the same view without hidden edges."""
    spec = {**_json("flagship", "spec.json"), "layout_rules": 3, "layout": {}}
    views = [v for v in spec["views"] if v["kind"] == "orthographic"]
    assert {v["id"] for v in views} == {"front", "top", "left"}
    spec["views"] = [{**v, "show_hidden": v["id"] in shown_in} for v in views]
    result = build_drawing(DrawingSpec.model_validate(spec), cad, RULES2 / "flagship" / "part.FCStd")  # fmt: skip
    out = _export(cad, result.document, "DXF")
    svg = Path(_export(cad, result.document, "SVG").data["file"]).read_text("utf-8")
    assert sorted(re.findall(r'<g id="view_([a-z]+)_hidden"', svg)) == solid
    said = [w.message for w in out.warnings if w.code == "DXF_HIDDEN_EDGES_SOLID"]
    assert out.data["report"].get("dxf_solid_hidden_edges", []) == solid
    assert len(said) == (1 if solid else 0)
    if said:
        where = "this view" if len(solid) == 1 else "these views"
        assert f"solid lines in {where}: {', '.join(solid)}." in said[0]
        assert ("the outline of the underside" in said[0]) == ("top" in solid)
    entities = _entities(Path(out.data["file"]).read_bytes())
    # What the warning says: the lines are there, and the file has no dashed line type to tell them apart.
    types = {e[2].upper() for e in entities if e[0] == "LTYPE"}
    assert types <= {"BYBLOCK", "BYLAYER", "CONTINUOUS"}
    front = [e for e in entities if e.get(8) == "view_front" and e[0] in ("LINE", "SPLINE")]  # fmt: skip
    inside = [
        e for e in front
        if e[0] == "LINE" and e[10] == e[11] and float(e[10]) not in _ends(front)
    ]  # fmt: skip
    assert bool(inside) == ("front" in solid)


def _ends(lines: list[dict[int, str]]) -> set[float]:
    """The left and right end of a view: x of its outline."""
    xs = [float(e[c]) for e in lines if e[0] == "LINE" for c in (10, 11)]
    return {min(xs), max(xs)}
