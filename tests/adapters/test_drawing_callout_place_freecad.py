"""Hole callouts outside the part on real FreeCAD (layout rules 2, D-060).

``tests/fixtures/drawings/rules1`` was made by commit b655bf5 on FreeCAD 1.1.4, before drawings stored layout rules:
a plate with 20 holes and the flagship, each with its part, saved drawing, spec and what the exports were.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from engineering.drawing_engine import read_pdf
from engineering.drawing_engine.build import build_drawing
from engineering.drawing_engine.dxf import _pairs, plain_text
from engineering.drawing_engine.pdf import pdf_text
from engineering.drawing_engine.spec import DrawingSpec
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_drawing_hole_limit_freecad import _export, _grid, _sha, cad  # noqa: F401
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad

RULES1 = Path(__file__).parents[1] / "fixtures" / "drawings" / "rules1"
NAMES = ("plate20", "flagship")


def _json(name: str, file: str) -> dict:
    return json.loads((RULES1 / name / file).read_text(encoding="utf-8"))


def _entities(data: bytes) -> list[dict[int, str]]:
    """Every DXF entity as ``{group code: first value}`` with its kind under 0."""
    out: list[dict[int, str]] = []
    for code, value in _pairs(data.decode("utf-8")):
        if code == 0:
            out.append({0: value})
        elif out:
            out[-1].setdefault(code, value)
    return out


@pytest.mark.parametrize("name", NAMES)
def test_a_drawing_saved_before_exports_as_before(ex, name) -> None:  # noqa: F811
    expected, spec = _json(name, "expected.json"), _json(name, "spec.json")
    documents = ex.workspace_root / "documents"
    documents.mkdir(exist_ok=True)
    shutil.copy(RULES1 / name / "drawing.FCStd", documents / "old.FCStd")
    shutil.copy(RULES1 / name / "part.FCStd", documents / f"{spec['source_document']}.FCStd")  # fmt: skip
    for fmt in ("SVG", "PDF", "DXF"):
        out = ex.execute("export_drawing", {"format": fmt, "name": f"o_{fmt.lower()}"}, source_document="old")  # fmt: skip
        assert out.ok, out.error
        assert _sha(out.data["file"]) == expected["sha256"][fmt], fmt
        if fmt == "SVG":
            assert json.loads(json.dumps(out.data["report"])) == expected["report"]
            checks = [[c["id"], c["status"]] for c in out.data["validation"]["checks"]]
            assert checks == expected["checks"]


@pytest.mark.parametrize("name", NAMES)
def test_an_old_spec_is_drawn_again_as_before(cad, name) -> None:  # noqa: F811
    """What a layout edit of an old drawing does."""
    spec = DrawingSpec.model_validate(_json(name, "spec.json"))
    result = build_drawing(spec, cad, RULES1 / name / "part.FCStd")
    assert result.preview_sha256 == _json(name, "expected.json")["sha256"]["SVG"]


@pytest.mark.parametrize(
    ("name", "over", "text"),
    [
        ("plate20", {}, "20× Ø8"),
        ("plate20", {"scale": 0.5}, "20× Ø8"),
        ("flagship", {}, "4× Ø8"),
        ("flagship", {"standard": "ASME", "projection": "third_angle"}, "4X Ø8"),
    ],
)
def test_the_callout_is_outside_in_every_format(cad, name, over, text) -> None:  # noqa: F811
    from tests.unit.test_drawing_callout_place import callouts_are_outside

    spec = {**_json(name, "spec.json"), "layout_rules": 2, "layout": {}, **over}
    models = []
    with pytest.MonkeyPatch.context() as patch:
        from cad_engine.executor import primitives

        real = primitives.render_svg
        patch.setattr(primitives, "render_svg", lambda m: (models.append(m), real(m))[1])  # fmt: skip
        result = build_drawing(DrawingSpec.model_validate(spec), cad, RULES1 / name / "part.FCStd")  # fmt: skip
    model = models[-1]
    checks = {c["id"]: c for c in result.validation["checks"]}
    assert result.validation["status"] == "pass"
    assert checks["dimension_labels_clear"]["status"] == "pass"
    assert callouts_are_outside(model) == [text]
    pdf = _export(cad, result.document, "PDF")
    assert pdf_text(text) in read_pdf(Path(pdf.data["file"]).read_bytes())["text"]

    # The DXF: the text stands outside the top view, and a line runs from the rim of a hole to it.
    before = _sha(Path(result.native_file))
    dxf = _export(cad, result.document, "DXF")
    found = _entities(Path(dxf.data["file"]).read_bytes())
    (label,) = [e for e in found if e[0] == "TEXT" and plain_text(e.get(1, "")) == text]
    top = next(v for v in model.views if v.direction == "top")
    box = top.sheet_bounds()
    x, y = float(label[11]), float(label[21])
    assert x > box.max[0] or y > box.max[1]
    d = next(d for d in model.dimensions if d.kind == "diameter")
    cx, cy = (c + p * top.scale for c, p in zip(top.center_mm, d.p1))
    radius = d.value_mm / 2 * top.scale
    leaders = []
    for e in found:
        if e[0] == "LINE" and e.get(8) == f"view_{top.id}":
            ends = [(float(e[10]), float(e[20])), (float(e[11]), float(e[21]))]
            on_rim = [abs(((px - cx) ** 2 + (py - cy) ** 2) ** 0.5 - radius) < 0.01 for px, py in ends]  # fmt: skip
            leaders += [b for a, b in (ends, ends[::-1]) if any(on_rim) and abs(((a[0] - cx) ** 2 + (a[1] - cy) ** 2) ** 0.5 - radius) < 0.01 and b[0] > box.max[0]]  # fmt: skip
    assert len(leaders) == 1 and abs(leaders[0][1] - y) < 3.5
    assert _sha(Path(result.native_file)) == before  # an export changes no drawing


def test_forty_holes_have_no_callout_and_still_warn(ex, cad) -> None:  # noqa: F811
    assert len(_solid(ex, "perforated", _grid(8, 5))) == 40
    source = ex._document_path("perforated")
    spec = {**_json("plate20", "spec.json"), "layout_rules": 2, "source_sha256": _sha(source)}  # fmt: skip
    result = build_drawing(DrawingSpec.model_validate(spec), cad, source)
    assert "DRAWING_OMITS_HOLES" in [w["code"] for w in result.warnings]
    assert not [d for d in result.report["dimensions"] if d["kind"] == "diameter"]
    dxf = _export(cad, result.document, "DXF")
    assert "DRAWING_OMITS_HOLES" in [w.code for w in dxf.warnings]
