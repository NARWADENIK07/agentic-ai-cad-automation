"""F33-HOLE-Z regression, real FreeCAD: the position of a hole along its axis (defect since F04).

Hand values. Before the fix ``center_mm`` left out where the cylinder starts along its axis.
"""

from __future__ import annotations

import subprocess

import pytest

from tests.adapters.test_drawing_freecad import ex, part, workspace  # noqa: F401
from tests.adapters.test_features_freecad import build_plate, hole_params, mm, run

pytestmark = pytest.mark.freecad


def _solid(ex, name: str, expression: str) -> list[dict]:  # noqa: F811
    """Save ``expression`` (a Part solid) with FreeCAD and return the holes measured in the saved file."""
    target = ex.workspace_root / "documents" / f"{name}.FCStd"
    target.parent.mkdir(parents=True, exist_ok=True)
    script = ex.workspace_root / f"{name}.py"
    script.write_text(
        "import FreeCAD as App, Part\n"
        "V, box, cyl = App.Vector, Part.makeBox, Part.makeCylinder\n"
        "doc = App.newDocument('part')\n"
        "o = doc.addObject('Part::Feature', 'Block')\n"
        f"o.Shape = {expression}\n"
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
    out = ex.execute("inspect_shape", {}, source_document=name)
    assert out.ok, out.error
    return out.data["body"]["holes"]


def test_a_blind_hole_from_the_top_starts_at_its_bottom(ex) -> None:  # noqa: F811
    # Plate z 0..10, bore 6 deep from the top: it runs from z = 4 to z = 10.
    (hole,) = _solid(ex, "blind", "box(120, 80, 10).cut(cyl(4, 6, V(30, 40, 4)))")
    assert hole["center_mm"] == pytest.approx([30, 40, 4], abs=1e-6)
    assert hole["depth_mm"] == pytest.approx(6)


def test_flagship_through_holes_start_at_the_bottom_face(ex, part) -> None:  # noqa: F811
    holes = ex.execute("inspect_document", {}, source_document=part).data["body"][
        "holes"
    ]
    assert len(holes) == 4
    assert [h["center_mm"][2] for h in holes] == pytest.approx([0] * 4, abs=1e-6)
    assert [h["depth_mm"] for h in holes] == pytest.approx([10] * 4)


def test_a_blind_partdesign_hole_from_the_top(ex) -> None:  # noqa: F811
    plate = build_plate(ex)
    params = hole_params(
        positions=[{"x": mm(60), "y": mm(40)}], through_all=False, depth=mm(6)
    )
    run(ex, "add_hole", params, plate, "top6")
    (hole,) = ex.execute("inspect_document", {}, source_document="top6").data["body"][
        "holes"
    ]
    assert hole["center_mm"] == pytest.approx([60, 40, 4], abs=1e-6)


def test_the_order_of_holes_does_not_change(ex) -> None:  # noqa: F811
    """Saved drawings store ``hole_index``. Two holes along X keep the order they had before the fix, although
    their corrected x positions (90 and 0) would sort the other way."""
    holes = _solid(
        ex,
        "side",
        "box(100, 60, 40).cut(cyl(3, 10, V(0, 40, 20), V(1, 0, 0)))"
        ".cut(cyl(5, 10, V(90, 20, 20), V(1, 0, 0)))",
    )
    assert [h["diameter_mm"] for h in holes] == pytest.approx([10, 6])
    assert holes[0]["center_mm"] == pytest.approx([90, 20, 20], abs=1e-6)
    assert holes[1]["center_mm"] == pytest.approx([0, 40, 20], abs=1e-6)


def test_the_depth_of_two_bores_on_one_axis_does_not_change(ex) -> None:  # noqa: F811
    """Two 5 mm flanges bored on one axis are still reported as one hole (F33-HOLE-MERGE), 5 deep, not 25."""
    holes = _solid(
        ex,
        "flanges",
        "box(60, 40, 5).fuse(box(60, 40, 5, V(0, 0, 20))).fuse(box(5, 40, 25))"
        ".cut(cyl(3, 5, V(30, 20, 0))).cut(cyl(3, 5, V(30, 20, 20)))",
    )
    assert len(holes) == 1
    assert holes[0]["depth_mm"] == pytest.approx(5)
    assert holes[0]["center_mm"] == pytest.approx([30, 20, 0], abs=1e-6)


# (part, number of holes). The solids of the detail tests and of the section tests (blind and through holes).
def _test_parts():
    from tests.adapters import test_drawing_detail_freecad as detail

    section = (
        "box(120, 80, 10).fuse(box(20, 20, 30, V(100, 60, 0)))"
        ".fuse(box(30, 10, 25, V(-30, 0, 0))).removeSplitter()"
        ".cut(cyl(4, 6, V(30, 40, 4))).cut(cyl(3, 10, V(90, 40, 0))).cut(cyl(5, 10, V(60, 65, 0)))"
    )
    return {"detail": (detail.PART, 4), "section": (section, 3)}


@pytest.mark.parametrize("name", ["detail", "section"])
def test_measure_holes_and_the_f22_recognizer_agree(ex, name) -> None:  # noqa: F811
    """Two separate rules in the runtime, run on the same saved solid: same positions, diameters and axes."""
    import json
    from pathlib import Path

    from cad_engine.runtime import freecad_runtime

    expression, count = _test_parts()[name]
    assert len(_solid(ex, name, expression)) == count
    found = ex.workspace_root / f"{name}.json"
    script = ex.workspace_root / f"{name}_parity.py"
    script.write_text(
        "import json, sys\n"
        "import FreeCAD as App\n"
        f"sys.path.insert(0, {str(Path(freecad_runtime.__file__).parent)!r})\n"
        "import freecad_runtime as rt\n"
        f"doc = App.openDocument({str(ex.workspace_root / 'documents' / (name + '.FCStd'))!r})\n"
        "shape = doc.getObject('Block').Shape\n"
        "rec = [f for f in rt._recognize_features(shape)['features'] if f['type'] == 'hole']\n"
        f"json.dump([rt._measure_holes(shape), rec], open({str(found)!r}, 'w'))\n",
        encoding="utf-8",
    )
    subprocess.run(
        [str(ex.freecad_cmd), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=False,  # the written file is the evidence
    )

    def key(hole):
        return tuple(round(c, 3) for c in hole["center_mm"])

    measured, recognized = (sorted(h, key=key) for h in json.loads(found.read_text()))
    assert len(measured) == len(recognized) == count
    for a, b in zip(measured, recognized):
        assert a["center_mm"] == pytest.approx(b["center_mm"], abs=1e-6)
        assert a["diameter_mm"] == pytest.approx(b["diameter_mm"], abs=1e-6)
        assert a["axis"] == pytest.approx(b["axis"], abs=1e-6)
