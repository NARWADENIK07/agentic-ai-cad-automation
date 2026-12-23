"""F33 stage (b), real FreeCAD: ``inspect_shape`` on saved documents (D-048 addendum 2)."""

from __future__ import annotations

import subprocess

import pytest

from cad_adapters.base import AdapterConfig, OperationRequest
from cad_adapters.freecad.adapter import FreeCADAdapter
from common.errors import ErrorCode
from tests.adapters.test_drawing_freecad import ex, part, workspace  # noqa: F401
from tests.adapters.test_features_freecad import mm, run

pytestmark = pytest.mark.freecad


def test_a_body_gives_the_same_holes_and_box_as_inspect_document(ex, part) -> None:  # noqa: F811
    shape = ex.execute("inspect_shape", {}, source_document=part)
    assert shape.ok, shape.error
    body = ex.execute("inspect_document", {}, source_document=part).data["body"]
    assert len(shape.data["body"]["holes"]) == 4
    for key in ("holes", "bounding_box_mm", "solid_count"):
        assert shape.data["body"][key] == body[key]


def test_a_primitive_without_a_body_is_measured(ex) -> None:  # noqa: F811
    box = {"length": mm(40), "width": mm(30), "height": mm(10)}
    assert ex.execute("create_box", box, document_name="box").ok
    assert (
        ex.execute("inspect_document", {}, source_document="box").error.code
        == ErrorCode.NOT_FOUND
    )
    out = ex.execute("inspect_shape", {}, source_document="box")
    assert out.ok, out.error
    body = out.data["body"]
    assert body["bounding_box_mm"]["size"] == pytest.approx([40, 30, 10])
    assert body["volume_mm3"] == pytest.approx(12000)
    assert body["solid_count"] == 1 and body["holes"] == []


def test_a_sketch_only_document_has_no_solid(ex) -> None:  # noqa: F811
    from tests.adapters.conformance import SKETCH

    run(ex, "create_sketch", SKETCH, None, "flat")
    out = ex.execute("inspect_shape", {}, source_document="flat")
    assert out.error.code == ErrorCode.INVALID_OPERATION
    assert out.error.details["reason"] == "no_solid"


def test_auto_scale_works_on_a_primitive(ex) -> None:  # noqa: F811
    box = {"length": mm(40), "width": mm(30), "height": mm(10)}
    assert ex.execute("create_box", box, document_name="box").ok
    adapter = FreeCADAdapter()
    config = AdapterConfig(workspace_root=str(ex.workspace_root), timeout_seconds=180)
    assert adapter.connect(config).ok
    out = adapter.execute_operation(
        OperationRequest(
            operation="create_drawing",
            params={
                "source_document": "box",
                "sheet": "A3",
                "standard": "ISO",
                "projection": "third_angle",
                "scale": "auto",
                "views": ["front", "top"],
            },
            target_name="boxdwg",
        )
    )
    assert out.ok, out.error
    # Hand check, A3 usable 400 x 257: at 5:1 the width is 200 + 50, the height 50 + 25 + 150 + 50 = 275 (too
    # high); at 2:1 the height is 20 + 25 + 60 + 50 = 155, which fits.
    assert out.data["scale"] == 2.0


def test_two_solids_are_refused_not_merged(ex) -> None:  # noqa: F811
    """FreeCAD itself saves a document with two separate boxes; the operation must refuse it."""
    target = ex.workspace_root / "documents" / "two.FCStd"
    target.parent.mkdir(parents=True, exist_ok=True)
    script = ex.workspace_root / "two.py"
    script.write_text(
        "import FreeCAD as App, Part\n"
        "doc = App.newDocument('two')\n"
        "for i in (0, 1):\n"
        "    o = doc.addObject('Part::Feature', 'Block%d' % i)\n"
        "    o.Shape = Part.makeBox(10, 10, 10, App.Vector(30 * i, 0, 0))\n"
        f"doc.saveAs({str(target)!r})\n",
        encoding="utf-8",
    )
    subprocess.run(
        [str(ex.freecad_cmd), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=False,  # the saved file is the evidence, not the exit code
    )
    assert target.is_file()
    out = ex.execute("inspect_shape", {}, source_document="two")
    assert out.error.code == ErrorCode.INVALID_PARAMETERS
    assert out.error.details["reason"] == "multi_solid"
    assert out.error.details["solids_found"] == 2
