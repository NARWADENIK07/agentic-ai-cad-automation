"""F33-NATIVE-TITLE (D-066): the title block in the FreeCAD document has the cells of the PDF and SVG, without FreeCAD."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

from cad_engine.runtime import freecad_runtime as runtime
from engineering.drawing_engine import models, primitives, titleblock

SVG = "{http://www.w3.org/2000/svg}"
EDITABLE = "{https://www.freecad.org/wiki/index.php?title=Svg_Namespace}editable"
GIVEN = {
    "title": "Mounting plate",
    "drawing_number": "SAMPLE-001",
    "revision": "A",
    "legal_owner": "Sample organization",
    "creator": "Sample user",
    "document_type": "Part drawing",
    "date_of_issue": "2026-12-24",
    "source_revision": "rev_1",
}
CHOSEN = {
    "general_tolerance": "ISO 2768-f",
    "material": " S235JR ",
    "approved_by": "Sample checker",
}


def document(**meta):
    stored = {
        "cadstudio_title": "Mounting plate",
        "cadstudio_scale": "0.5",
        "cadstudio_projection": "first_angle",
        "cadstudio_standard": "ISO",
        "cadstudio_source_document": "plate",
        "cadstudio_source_sha256": "ab" * 32,
    }
    return SimpleNamespace(Meta={**stored, **meta})


def test_the_cells_are_those_of_the_app() -> None:
    labels = {k: v for k, v in primitives.FIELD_LABELS.items() if k != "footer"}
    assert dict(runtime._TITLE_CELLS) == labels
    assert runtime._TITLE_FOOTER == titleblock.FOOTER
    assert (primitives.TB_COLUMNS, primitives.TB_ROWS) == (4, 5)
    assert runtime._SHEET_MM == models.SHEET_SIZES_MM


@pytest.mark.parametrize("sheet", ["A4", "A3", "A2", "A1", "A0"])
def test_the_template_has_every_cell_empty_and_inside_its_column(sheet) -> None:
    root = ET.fromstring(runtime._sheet_template(sheet).encode())
    w, h = models.SHEET_SIZES_MM[sheet]
    assert (root.get("width"), root.get("height")) == (f"{w:g}mm", f"{h:g}mm")
    cells = {t.get(EDITABLE): t for t in root.iter(f"{SVG}text") if t.get(EDITABLE)}
    assert list(cells) == [name for name, _ in runtime._TITLE_CELLS]
    for cell in cells.values():
        assert not "".join(cell.itertext())
        assert 10 < float(cell.get("x")) < w - 10
        assert h - 30 < float(cell.get("y")) < h - 10
    assert len({(c.get("x"), c.get("y")) for c in cells.values()}) == len(cells)


@pytest.mark.parametrize("more", [{}, CHOSEN])
@pytest.mark.parametrize("scale", [0.1, 0.2, 0.5, 1.0, 2.0, 5.0])
@pytest.mark.parametrize("projection", ["first_angle", "third_angle"])
def test_the_values_are_those_of_the_pdf(more, scale, projection) -> None:
    doc = document(cadstudio_scale=repr(scale), cadstudio_projection=projection)
    printed = titleblock.build_title_block(
        {**GIVEN, "source_part": "plate", "source_sha256": "ab" * 32},
        projection=projection,
        standard="ISO",
        scale_label=models.scale_label(scale),
        **more,
    )
    printed.pop("footer")
    assert runtime._title_values(doc, {**GIVEN, **more}) == printed


def test_a_drawing_without_a_title_block_yet_makes_nothing_up() -> None:
    values = runtime._title_values(document(), {})
    assert values["general_tolerance"] == values["material"] == "Not specified"
    for name in ("drawing_number", "revision", "legal_owner", "creator", "approved_by", "date_of_issue"):  # fmt: skip
        assert values[name] == ""


def test_a_value_that_freecad_does_not_keep_is_a_failure() -> None:
    class Forgetful:
        EditableTexts = property(lambda self: {"material": "Sample"}, lambda self, v: None)  # fmt: skip

    doc = document()
    doc.getObject = lambda name: SimpleNamespace(Template=Forgetful())
    with pytest.raises(runtime._Failure) as err:
        runtime._fill_template(doc, GIVEN)
    assert "native_title_block" in json.dumps(err.value.args, default=str) + str(vars(err.value))  # fmt: skip
