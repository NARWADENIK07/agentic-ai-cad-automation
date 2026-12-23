"""K-2 (D-057) on real FreeCAD: plain sheets state their projection, and a sheet drawn the other way is refused."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from engineering.drawing_engine import read_dxf, read_pdf
from engineering.drawing_engine.standards import projection_label
from tests.adapters.test_drawing_freecad import build_drawing, ex, part, workspace  # noqa: F401

pytestmark = pytest.mark.freecad


def _export(ex, doc: str, fmt: str):  # noqa: F811
    return ex.execute("export_drawing", {"format": fmt, "name": f"{doc}_{fmt}"}, source_document=doc)  # fmt: skip


def _without_record(ex, doc: str) -> str:  # noqa: F811
    """A copy of the drawing as it was saved before D-048: no projection in the document."""
    path = ex._document_path(doc)
    target = path.with_name("old.FCStd")
    script = ex.workspace_root / "strip.py"
    script.write_text(
        "import FreeCAD as App\n"
        f"doc = App.openDocument({str(path)!r})\n"
        "meta = dict(doc.Meta)\n"
        "del meta['cadstudio_projection']\n"
        "doc.Meta = meta\n"
        f"doc.saveAs({str(target)!r})\n",
        encoding="utf-8",
    )
    subprocess.run(
        [str(ex.freecad_cmd), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=False,  # the saved file is the evidence
    )
    assert target.is_file()
    return "old"


@pytest.mark.parametrize("projection", ["first_angle", "third_angle"])
def test_a_plain_sheet_states_its_projection(ex, part, projection) -> None:  # noqa: F811
    doc, _ = build_drawing(ex, part, stated=projection)
    label = projection_label(projection)
    for fmt in ("SVG", "PDF", "DXF"):
        out = _export(ex, doc, fmt)
        assert out.ok, out.error
        checks = {c["id"]: c["status"] for c in out.data["validation"]["checks"]}
        assert checks["projection_arrangement"] == "pass"
        data = Path(out.data["file"]).read_bytes()
        codes = {w.code for w in out.warnings}
        if fmt == "DXF":
            assert not any("PROJECTION" in t for t in read_dxf(data).texts)
            assert "DXF_OMITS_PROJECTION" in codes
        else:
            text = data.decode() if fmt == "SVG" else read_pdf(data)["text"]
            assert label in text and "DXF_OMITS_PROJECTION" not in codes


@pytest.mark.parametrize(
    ("stated", "drawn"), [("first_angle", "third_angle"), ("third_angle", "first_angle")]
)  # fmt: skip
def test_a_sheet_drawn_the_other_way_is_refused(ex, part, stated, drawn) -> None:  # noqa: F811
    doc, _ = build_drawing(ex, part, stated=stated, drawn=drawn)
    out = _export(ex, doc, "SVG")
    assert not out.ok and out.error.code == "GEOMETRY_VALIDATION_FAILED"
    assert f"states {projection_label(stated)}" in out.error.message
    assert f"drawn as {projection_label(drawn)}" in out.error.message
    assert f"make the drawing again with the projection {drawn}" in out.error.message
    assert not list((ex.workspace_root / "exports").glob("*.svg"))


def test_a_drawing_saved_without_a_projection_is_exported_as_before(ex, part) -> None:  # noqa: F811
    doc, _ = build_drawing(ex, part)
    new = _export(ex, doc, "SVG")
    old = _export(ex, _without_record(ex, doc), "SVG")
    assert new.ok and old.ok, (new.error, old.error)
    before, after = (
        Path(o.data["file"]).read_text(encoding="utf-8") for o in (old, new)
    )
    lines = [x for x in after.splitlines() if "THIRD ANGLE PROJECTION" not in x]
    assert before.splitlines() == lines  # the label is the only difference
    assert old.data["report"]["projection"] == "third_angle"
    assert "projection_arrangement" not in {c["id"] for c in old.data["validation"]["checks"]}  # fmt: skip
