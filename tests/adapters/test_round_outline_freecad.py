"""The overall size of a round outline in drawings (F24-ROUND-OUTLINE, D-098). Marked ``freecad``.

TechDraw gives a circle no corner points at its ends, and the pieces a curve is drawn with lie up to 0.02 mm inside
it. Lengths in mm. The parts are made once and only read.
"""

from __future__ import annotations

import re
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any

import pytest

from backend.app.core.environment_check import OUTPUT_DIR
from cad_engine.executor import batch
from cad_engine.executor.batch import BatchCall
from scripts import flagship_drawing
from tests.adapters.test_drawing_freecad import pos
from tests.adapters.test_exact_box_freecad import TOP, hole, rounding
from tests.adapters.test_plain_box_freecad import draw, near, plain, spec
from tests.adapters.test_vocabulary_freecad import BLOCK, Part, mm, pad, pt

pytestmark = pytest.mark.freecad

Step = tuple[str, dict[str, Any]]


def disc(radius: float, thick: float = 10) -> tuple[Step, ...]:
    circle = {"type": "circle", "center": pt(0, 0), "radius": mm(radius)}
    return ("create_sketch", {"sketch_id": "base", "geometry": [circle]}), pad("p", "base", thick)  # fmt: skip


def round_ends(end: tuple[float, float]) -> tuple[Step, ...]:
    """A plate 40 wide and 10 thick with round ends, from (-15, 0) to ``end``."""
    slot = {"type": "slot", "start": pt(-15, 0), "end": pt(*end), "width": mm(40)}
    return ("create_sketch", {"sketch_id": "base", "geometry": [slot]}), pad("p", "base", 10)  # fmt: skip


# six holes on a circle of 90 around the origin, the first one at the right
RING = [(45, 0), (22.5, 38.971143), (-22.5, 38.971143), (-45, 0), (-22.5, -38.971143), (22.5, -38.971143)]  # fmt: skip
STEPS: dict[str, tuple[Step, ...]] = {
    "disc": disc(30),
    "disc_61": disc(30.685),
    "rim": (*disc(30), rounding("rim", {"kind": "loop", "on": TOP, "loop": "outer"}, 2)),
    "plate": round_ends((15, 0)),
    "plate_hole": (*round_ends((15, 0)), hole("h", 15, 0, diameter=mm(12))),
    "turned": round_ends((10.98076211, 15)),
    "flange": (
        *disc(60, 15),
        hole("bore", 0, 0, diameter=mm(50)),
        hole("bolts", 0, 0, diameter=mm(9), positions=[pt(*p) for p in RING]),
    ),
    "block": (*BLOCK, hole("h", 15, 10)),
}  # fmt: skip


class Bench:
    def __init__(self, folder: Path) -> None:
        self.part = Part(folder)
        self.names = {name: self.part.build(*steps)[0] for name, steps in STEPS.items()}

    def file(self, name: str) -> Path:
        return self.part.folder / "documents" / f"{self.names[name]}.FCStd"

    def view(self, name: str, direction: str) -> tuple[str, dict[str, Any]]:
        """One view at 1:1 on a sheet of its own: ``(document, reported view)``."""
        doc = f"sheet_{uuid.uuid4().hex[:8]}"
        page = {"source_document": self.names[name], "scale": 1.0, "sheet": "A3", "standard": "ISO", "projection": "first_angle"}  # fmt: skip
        view = {"view_id": "v", "direction": direction, "position": pos(200, 150), "show_hidden": False}  # fmt: skip
        done = self.part.ex.execute_batch(
            [
                BatchCall("create_drawing", page, None, f"{doc}_0"),
                BatchCall("add_view", view, None, doc, f"{doc}_0"),
            ]
        )
        assert done[-1].ok, done[-1].error
        return doc, done[-1].data["view"]


@pytest.fixture(scope="module")
def bench():
    folder = OUTPUT_DIR / "test_workspaces" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    yield Bench(folder)
    shutil.rmtree(folder, ignore_errors=True)


def overall(found: dict[str, float]) -> list[float]:
    return [found[f"overall_{axis}"] for axis in "xyz"]


@pytest.mark.parametrize(
    ("name", "size"),
    [
        ("disc", [60, 60, 10]),
        ("plate", [70, 40, 10]),
        ("plate_hole", [70, 40, 10]),
        ("flange", [120, 120, 15]),
        ("turned", [65.9808, 55, 10]),
        ("disc_61", [61.37, 61.37, 10]),
    ],
)
def test_a_round_outline_is_drawn_with_its_real_size(bench, name, size) -> None:
    found = draw(bench.file(name), plain("front", "top", "left"))
    assert overall(found) == near(size)
    if name == "plate_hole":
        assert [found["hole_0_x"], found["hole_0_y"]] == near([50, 20])
    if (
        name == "flange"
    ):  # from the left and lower end of the outline, which is a curve there
        places = {k: v for k, v in found.items() if re.fullmatch(r"hole_\d+_[xy]", k)}
        assert sorted(places.values()) == near(sorted([15, 60, 37.5, 21.0289, 98.9711, 60, 82.5, 105]))  # fmt: skip


def test_a_flange_is_drawn_with_every_step_in_a_process_of_its_own(
    bench, monkeypatch
) -> None:
    """The saved dimension is opened again and again."""
    monkeypatch.setattr(batch, "_group", lambda *_: [])
    found = draw(bench.file("flange"), plain("front", "top", "left"))
    assert overall(found) == near([120, 120, 15])


def test_a_flange_is_drawn_with_section_and_detail(bench) -> None:
    section = {"id": "sec_a", "kind": "section", "base_view": "top", "show_hidden": False, "cut": {"axis": "y", "feature": "hole_0"}, "label": "A"}  # fmt: skip
    detail = {"id": "det_b", "kind": "detail", "base_view": "top", "show_hidden": False, "anchor": "hole_0", "radius_mm": 12.0, "scale": 2.0, "label": "B"}  # fmt: skip
    found = draw(bench.file("flange"), [*plain("front", "top", "left"), section, detail])  # fmt: skip
    assert overall(found) == near([120, 120, 15])


def dxf_dimensions(path: Path) -> list[dict[str, str]]:
    """The group codes of every DIMENSION in the file, the first value of each."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    found: list[dict[str, str]] = []
    for code, value in zip(lines[0::2], lines[1::2], strict=False):
        if code.strip() == "0":
            found.append({"0": value.strip()})
        elif found:
            found[-1].setdefault(code.strip(), value.strip())
    return [entity for entity in found if entity["0"] == "DIMENSION"]


def test_the_dxf_has_both_overall_sizes_from_end_to_end(bench) -> None:
    source = bench.file("flange")
    with flagship_drawing._workspace() as folder:
        try:
            flagship_drawing.drawing(Path(folder), spec(source, plain("top")), source)
        except Exception as exc:
            checks = getattr(exc, "details", {}).get("validation", {}).get("checks", [])
            pytest.fail(f"refused: {[(c['id'], c['expected'], c['measured']) for c in checks if c['status'] == 'fail'] or exc}")  # fmt: skip
        sizes = [d for d in dxf_dimensions(Path(folder) / "exports/flagship.dxf") if d.get("1") == "120"]  # fmt: skip
    assert len(sizes) == 2
    ends = [[(float(d[f"1{n}"]), float(d[f"2{n}"])) for n in (3, 4)] for d in sizes]
    (wide,) = [e for e in ends if e[0][1] == pytest.approx(e[1][1], abs=0.001)]
    (high,) = [e for e in ends if e[0][0] == pytest.approx(e[1][0], abs=0.001)]
    assert abs(wide[1][0] - wide[0][0]) == pytest.approx(120, abs=0.001)
    assert abs(high[1][1] - high[0][1]) == pytest.approx(120, abs=0.001)
    # Both lines cross in their middles, so all four ends lie on the circle of 120.
    middle = [tuple((a + b) / 2 for a, b in zip(*e, strict=True)) for e in (wide, high)]
    assert middle[0] == pytest.approx(middle[1], abs=0.001)


def test_the_limit_is_still_a_hundredth_of_a_millimetre(bench) -> None:
    doc, _ = bench.view("disc", "top")
    found = {}
    for axis in "xy":
        for wanted in (60, 60.02):
            size = {"dimension_id": "d", "view_id": "v", "kind": "length", "axis": axis, "expected_mm": wanted}  # fmt: skip
            done = bench.part.ex.execute("add_dimension", size, document_name=f"{doc}_{axis}_{wanted * 100:.0f}", source_document=doc)  # fmt: skip
            checks = (done.data if done.ok else done.error.details)["validation"]["checks"]  # fmt: skip
            measured = [(c["measured"], c["tolerance"]) for c in checks if c["id"] == "dimension_value_d"]  # fmt: skip
            found[axis, wanted] = (done.ok, *measured)
    right = (pytest.approx(60, abs=0.001), 0.01)
    assert found == {(a, w): (w == 60, right) for a in "xy" for w in (60, 60.02)}


# ---- guards: right before D-098 too
@pytest.mark.parametrize(
    ("name", "half"),
    [("disc", (30, 21.3868)), ("flange", (60, 40.7506)), ("rim", (30, 20.9928))],
)
def test_the_isometric_view_is_measured_as_before(bench, name, half) -> None:
    """It has no dimensions. Measured exactly it would grow, 21.403 for the disc, and move in older drawings."""
    _, view = bench.view(name, "isometric")
    x, y = half
    assert view["bounds"] == pytest.approx([-x, -y, x, y], abs=0.001)


def test_a_straight_outline_keeps_its_kind_of_dimension(bench) -> None:
    """Between two corner points, as in every older drawing."""
    doc, _ = bench.view("block", "top")
    for axis, wanted in (("x", 60), ("y", 40)):
        size = {"dimension_id": axis, "view_id": "v", "kind": "length", "axis": axis, "expected_mm": wanted}  # fmt: skip
        done = bench.part.ex.execute("add_dimension", size, document_name=f"{doc}_{axis}", source_document=doc)  # fmt: skip
        assert done.ok, done.error
        saved = bench.part.folder / "documents" / f"{doc}_{axis}.FCStd"
        with zipfile.ZipFile(saved) as archive:
            text = archive.read("Document.xml").decode()
        kinds = re.findall(r'type="(TechDraw::DrawViewDim\w*)" name="(\w+)"', text)
        assert kinds == [("TechDraw::DrawViewDimension", f"dim_{axis}")]
        assert len(re.findall(r'sub="Vertex\d+"', text)) >= 2
