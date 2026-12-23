"""F33 Step 4 part 3, real FreeCAD: the flagship drawing built from a ``DrawingSpec``."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import pytest

from cad_adapters.base import AdapterConfig
from cad_adapters.freecad.adapter import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from common.errors import CADError, ErrorCode
from engineering.drawing_engine.build import build_drawing
from engineering.drawing_engine.spec import DrawingSpec
from scripts import flagship_drawing
from scripts.flagship_drawing import LIMIT_S, _workspace, build_part, flagship_spec
from tests.unit.test_drawing_build import ungrouped

pytestmark = pytest.mark.freecad


@pytest.fixture(scope="module")
def stored():
    """The saved part (outside the build's workspace) and its spec."""
    with _workspace() as folder:
        ex = PrimitiveExecutor(folder, timeout_seconds=180)
        part = build_part(ex)
        shape = ex.execute("inspect_shape", {}, source_document=part)
        assert shape.ok, shape.error
        source = ex.workspace_root / "documents" / f"{part}.FCStd"
        yield source, flagship_spec(source, shape.data["body"]["holes"])


@pytest.fixture
def adapter():
    with _workspace() as folder:
        found = FreeCADAdapter()
        out = found.connect(AdapterConfig(workspace_root=folder, timeout_seconds=60))
        assert out.ok, out.error
        yield found, Path(folder)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_flagship_is_built_from_a_spec_within_the_limit(stored, adapter) -> None:
    source, spec = stored
    cad, _ = adapter
    before = _sha(source)
    start = time.perf_counter()
    result = build_drawing(spec, cad, source)
    seconds = time.perf_counter() - start
    assert seconds < LIMIT_S
    assert result.validation["status"] == "pass"
    checks = {c["id"]: c["status"] for c in result.validation["checks"]}
    for wanted in (
        "section_sec_a_hatch_area",
        "detail_det_b_scale_measured",
        "dimension_value_sec_a_depth",
        "dimension_labels_clear",
        "titleblock_fields",
        "projection_arrangement",
    ):
        assert checks[wanted] == "pass"
    assert len(result.report["dimensions"]) == 9
    assert result.layout.scale == result.report["scale"] == 1.0
    # Read from disk, not from the answer: both files exist, and the SVG shows every view of the spec.
    assert Path(result.native_file).is_file()
    svg = Path(str(result.preview_file))
    assert _sha(svg) == result.preview_sha256
    text = svg.read_text(encoding="utf-8")
    for view in spec.views:
        assert f'id="view_{view.id}"' in text
    for value in ("SAMPLE-001", "Remove burrs and sharp edges."):
        assert value in text
    assert _sha(source) == before == spec.source_sha256


def test_a_refused_view_gives_no_drawing_files(stored, adapter) -> None:
    source, spec = stored
    cad, folder = adapter
    # The spec alone cannot know it: the holes run along Z, so a cut across them is refused by FreeCAD.
    views = [
        v.model_copy(update={"base_view": "front", "cut": v.cut.model_copy(update={"axis": "z"})})
        if v.id == "sec_a"
        else v
        for v in spec.views
    ]  # fmt: skip
    with pytest.raises(CADError) as err:
        build_drawing(spec.model_copy(update={"views": views}), cad, source)
    assert err.value.code == ErrorCode.INVALID_PARAMETERS
    assert err.value.details["reason"] == "cut_not_along_hole"
    assert err.value.details["stage"] == "sections"
    assert not list(folder.rglob("*.svg"))


@pytest.fixture(scope="module")
def crowded():
    """A drawing made without grouped callouts (before D-056): two holes in a row, so two equal ``10.00`` labels
    overlap, which is a real warning."""
    with (
        _workspace() as parts,
        _workspace() as folder,
        pytest.MonkeyPatch.context() as old,
    ):
        ungrouped(old)
        ex = PrimitiveExecutor(parts, timeout_seconds=180)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(flagship_drawing, "CORNERS", ((10, 10), (50, 10)))
            part = build_part(ex)
        source = ex.workspace_root / "documents" / f"{part}.FCStd"
        top = {"id": "top", "kind": "orthographic", "direction": "top", "show_hidden": False}  # fmt: skip
        spec = DrawingSpec.model_validate(
            {
                "drawing_spec_version": "1",
                "source_document": "plate",
                "source_revision_id": "rev_sample",
                "source_sha256": _sha(source),
                "standard": "ISO",
                "projection": "first_angle",
                "sheet": "A3",
                "scale": 1.0,
                "views": [top],
                "title_block": flagship_drawing.FIELDS,
            }
        )
        cad = FreeCADAdapter(executor=PrimitiveExecutor(folder, timeout_seconds=60))
        assert cad.connect(AdapterConfig(workspace_root=folder)).ok
        yield cad, build_drawing(spec, cad, source), Path(folder)


def test_export_with_a_warning_is_written(crowded) -> None:
    cad, result, _ = crowded
    assert result.validation["status"] == "warn"
    assert _sha(Path(str(result.preview_file))) == result.preview_sha256
    out = cad._executor.execute(
        "export_drawing",
        {"format": "PDF", "name": "warned"},
        source_document=result.document,
    )
    assert out.ok, out.error
    assert out.data["validation"]["status"] == "warn"
    assert _sha(Path(out.data["file"])) == out.data["sha256"]


def test_export_with_a_failed_check_leaves_no_file(crowded, monkeypatch) -> None:
    from cad_engine.executor import primitives

    cad, result, folder = crowded
    broken = [{"id": "broken", "status": "fail"}]
    monkeypatch.setattr(primitives, "sheet_checks", lambda *_: broken)
    out = cad._executor.execute(
        "export_drawing",
        {"format": "SVG", "name": "refused"},
        source_document=result.document,
    )
    assert out.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    assert not list(folder.rglob("refused*"))
