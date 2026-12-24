"""The hole limit on real FreeCAD (D-059).

``tests/fixtures/drawings/limit16`` was made by commit 48bd385 on FreeCAD 1.1.4, before drawings stored a limit: the
plate 120 x 80 x 10 with 20 through holes of 8 mm, its saved drawing, the spec and what the exports were.
"""

from __future__ import annotations

import hashlib
import json
import shutil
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
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad

FIXTURE = Path(__file__).parents[1] / "fixtures" / "drawings" / "limit16"
EXPECTED = json.loads((FIXTURE / "expected.json").read_text(encoding="utf-8"))
OLD_SPEC = json.loads((FIXTURE / "spec.json").read_text(encoding="utf-8"))


def _sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _grid(nx: int, ny: int) -> str:
    dx, dy = 100 / (nx - 1), 60 / (ny - 1)
    return "box(120, 80, 10)" + "".join(
        f".cut(cyl(4, 10, V({10 + dx * i}, {10 + dy * j}, 0)))" for j in range(ny) for i in range(nx)
    )  # fmt: skip


@pytest.fixture
def cad(workspace):  # noqa: F811
    folder = str(workspace / "cad")
    adapter = FreeCADAdapter(executor=PrimitiveExecutor(folder, timeout_seconds=60))
    assert adapter.connect(AdapterConfig(workspace_root=folder)).ok
    return adapter


def _export(cad, document: str, fmt: str):
    out = cad._executor.execute(
        "export_drawing", {"format": fmt, "name": f"o_{fmt.lower()}"}, source_document=document
    )  # fmt: skip
    assert out.ok, out.error
    return out


def test_a_drawing_saved_with_sixteen_exports_as_before(ex) -> None:  # noqa: F811
    documents = ex.workspace_root / "documents"
    documents.mkdir(exist_ok=True)
    shutil.copy(FIXTURE / "drawing.FCStd", documents / "old.FCStd")
    shutil.copy(FIXTURE / "perforated.FCStd", documents / "perforated.FCStd")
    for fmt in ("SVG", "PDF", "DXF"):
        out = ex.execute("export_drawing", {"format": fmt, "name": f"o_{fmt.lower()}"}, source_document="old")  # fmt: skip
        assert out.ok, out.error
        assert _sha(out.data["file"]) == EXPECTED["sha256"][fmt], fmt
        if fmt == "SVG":
            assert json.loads(json.dumps(out.data["report"])) == EXPECTED["report"]
            checks = [[c["id"], c["status"]] for c in out.data["validation"]["checks"]]
            assert checks == EXPECTED["checks"]
            warnings = [w.model_dump(mode="json") for w in out.warnings]
            assert warnings == EXPECTED["warnings"]


def test_a_spec_without_a_limit_is_drawn_again_as_before(cad) -> None:
    """What a layout edit of an old drawing does: the same spec gives the same sheet."""
    result = build_drawing(DrawingSpec.model_validate(OLD_SPEC), cad, FIXTURE / "perforated.FCStd")  # fmt: skip
    assert result.preview_sha256 == EXPECTED["sha256"]["SVG"]
    assert result.warnings == EXPECTED["warnings"]


def test_a_new_drawing_of_twenty_holes_has_one_callout_and_no_skip(cad) -> None:
    spec = DrawingSpec.model_validate({**OLD_SPEC, "hole_limit": 32})
    result = build_drawing(spec, cad, FIXTURE / "perforated.FCStd")
    checks = {c["id"]: c for c in result.validation["checks"]}
    assert result.validation["status"] == "pass"
    assert checks["dimension_labels_clear"]["status"] == "pass"
    assert checks["callout_count_hole_group_0_d"]["measured"] == 20
    assert result.report["skipped"] == [] and result.warnings == []
    (callout,) = [d for d in result.report["dimensions"] if d["kind"] == "diameter"]
    assert (callout["text"], callout["count"]) == ("20× Ø8", 20)
    svg = Path(str(result.preview_file)).read_text(encoding="utf-8")
    assert svg.count(">20× Ø8<") == 1
    # The saved drawing remembers its limit, so an export from the file gives the same.
    pdf, dxf = (_export(cad, result.document, fmt) for fmt in ("PDF", "DXF"))
    assert pdf_text("20× Ø8") in read_pdf(Path(pdf.data["file"]).read_bytes())["text"]
    texts = [plain_text(t) for t in read_dxf(Path(dxf.data["file"]).read_bytes()).texts]
    assert "20× Ø8" in texts
    assert "DRAWING_OMITS_HOLES" not in [w.code for w in dxf.warnings]


def test_a_part_with_forty_holes_still_warns(ex, cad) -> None:  # noqa: F811
    assert len(_solid(ex, "perforated", _grid(8, 5))) == 40
    source = ex._document_path("perforated")
    spec = {**OLD_SPEC, "hole_limit": 32, "source_sha256": _sha(source)}
    result = build_drawing(DrawingSpec.model_validate(spec), cad, source)
    (warning,) = [w for w in result.warnings if w["code"] == "DRAWING_OMITS_HOLES"]
    assert warning["message"].startswith("8 holes have no dimensions, because a drawing gives dimensions for at most 32 holes.")  # fmt: skip
    assert "Ids: hole_32 to hole_39, " in warning["message"]
    assert (
        "The diameter of 32 equal holes is not shown, because 8 more like them"
        in warning["message"]
    )
    assert not [d for d in result.report["dimensions"] if d["kind"] == "diameter"]
