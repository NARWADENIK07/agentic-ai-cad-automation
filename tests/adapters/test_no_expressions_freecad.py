"""The studio never writes a FreeCAD expression, so no size of its parts is tied to another. Marked ``freecad``.

A change is refused when it moves another stored size (D-092). That can only happen to parts in which a person made
an expression; this test keeps it so. A new modeling operation must be added to the part below.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from cad_engine.schemas.features import ALL_MODELING_PARAMS
from tests.adapters.test_patterns_freecad import (
    ROW,
    boss,
    cut,
    hole,
    linear,
    link,
    mirror,
    polar,
    sink,
    way,
)
from tests.adapters.test_vocabulary_freecad import (
    BLOCK,
    change,
    datum,
    deg,
    mm,
    pad,
    part,  # noqa: F401  (the fixture)
    pocket,
    rect,
    turn,
)

pytestmark = pytest.mark.freecad

READ_ONLY = {"inspect_document"}


def expressions(file: Path) -> list[str]:
    """``object.path = expression`` for every expression in a saved document, read from the file without FreeCAD."""
    with zipfile.ZipFile(file) as archive:
        root = ElementTree.fromstring(archive.read("Document.xml"))
    engines, found = 0, []
    for owner in root.iter("Object"):
        for engine in owner.iter("ExpressionEngine"):
            engines += 1
            for item in engine.iter("Expression"):
                found.append(f"{owner.get('name')}.{item.get('path')} = {item.get('expression')}")  # fmt: skip
            assert int(engine.get("count", "-1")) == len(list(engine.iter("Expression")))  # fmt: skip
    assert engines, (
        f"{file.name}: FreeCAD stores expressions elsewhere now; this scan sees nothing"
    )
    return found


def assert_no_expressions(folder: Path) -> int:
    """Fails when a document in ``folder`` has an expression. Returns how many documents were read."""
    files = sorted(folder.glob("*.FCStd"))
    found = {f.name: e for f in files if (e := expressions(f))}
    assert not found, f"saved files with an expression: {found}"
    return len(files)


# a disc of radius 30, z 0 to 20; its top face is found by its height, because the lug stands on it
DISC_TOP = {"normal": "+Z", "at": {"offset": mm(20)}}
STEPS = (
    rect("ring", 0, 0, 30, 20, plane="XZ"),
    turn("add_revolve", "ring"),
    rect("g", 27, 8, 3, 3, plane="XZ"),
    ("add_groove", {"feature_id": "neck", "sketch_id": "g", "axis": "sketch_y", "angle": deg(360)}),
    rect("s", -4, -4, 8, 8, on=DISC_TOP),
    pad("lug", "s", 5),
    ("create_fillet", {"feature_id": "round", "radius": mm(2), "selector": {"kind": "parallel_to_axis", "axis": "Z"}}),
    ("create_chamfer", {"feature_id": "bevel", "size": mm(1), "selector": {"kind": "face_normal", "normal": "+Z"}}),
    rect("p", 8, -2, 4, 4, on=DISC_TOP),
    pocket("nest", "p", 3),
    datum("mid", 0.5, plane="YZ"),
    mirror(["nest"], "mid"),
    boss("post", (-16, 0), diameter=6, height=4, on=DISC_TOP),
    polar(["post"], 3),
    hole("tap", (22, 0), on=DISC_TOP, depth=15, thread={"size": "M3", "depth": mm(10)}, countersink=sink(5, 90)),
    linear(["tap"], way("Y", 8, 2)),
    hole("seat", (0, -22), on=DISC_TOP, diameter=mm(3), counterbore=cut(6, 2)),
    hole("plain", (0, 24), on=DISC_TOP, diameter=mm(4)),
)  # fmt: skip
CHANGES = (
    change("round", "radius", 2.2),
    change("bevel", "size", 0.9),
    change("g", "g_h", 4),
    change("nest", "length", 4),
    change("mid", "offset", 0.7),
    change("post", "height", 5),
    change("tap", "depth", 16),
    change("tap", "countersink_diameter", 5.5),
    change("row", "spacing", 9),
    change("seat", "counterbore_depth", 3),
    change("plain", "diameter", 5),
)

# a part of its own: a shell has room for the walls of simple faces only
CASE = (
    *BLOCK,
    ("add_shell", {"feature_id": "case", "open_faces": [{"normal": "+Z", "at": "max"}],
                   "thickness": mm(2), "direction": "inward"}),
    change("case", "thickness", 3),
)  # fmt: skip


def test_no_saved_file_of_the_studio_has_an_expression(part) -> None:  # noqa: F811
    used = {operation for operation, _ in (*STEPS, *CHANGES, *CASE)}
    assert used == set(ALL_MODELING_PARAMS) - READ_ONLY  # every modeling operation
    name, _ = part.build(*STEPS)
    name, _ = part.build(*CHANGES, source=name)
    assert {f["state"] for f in part.look(name)["features"]} == {"valid"}
    part.build(*CASE)
    # one saved file for each step and each change
    files = assert_no_expressions(part.folder / "documents")
    assert files == len(STEPS) + len(CHANGES) + len(CASE)


def test_the_scan_fails_on_a_file_with_an_expression(part) -> None:  # noqa: F811
    """Negative control: the same scan on a part in which a test helper ties a count to a length on purpose."""
    source, _ = part.build(*ROW)
    folder = part.folder / "documents"
    assert_no_expressions(folder)  # clean until the helper has linked it
    link(part, source, "row", "Occurrences", "block.Length / 5mm")
    with pytest.raises(AssertionError, match=r"linked\.FCStd.*row\.Occurrences = "):
        assert_no_expressions(folder)
