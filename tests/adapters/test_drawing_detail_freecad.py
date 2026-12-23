"""F33 stage (c), real FreeCAD: detail views read back from the saved output (D-048 addendum 3).

The export opens the saved .FCStd in a new process and the ratio is measured in the saved SVG. The wrong
drawings are made by changing the saved .FCStd itself with FreeCAD, not by changing data in the test.
"""

from __future__ import annotations

import math
import subprocess
import xml.etree.ElementTree as ET

import pytest

from common.errors import ErrorCode
from engineering.drawing_engine.dxf import read_dxf
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_features_freecad import mm, run
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad

# Plate 120 x 80 x 10 at the origin, so its center in the top view is (60, 40). Through holes along Z:
#   diameter 1.5 at (30, 20), the one to enlarge; an identical one at (30, 60);
#   diameter 1.5 would look the same everywhere, so there is also a diameter 1.6 at (3, 70), 3 mm from the
#   left edge, and a diameter 6 at (90, 40). A boss at the upper right makes the part asymmetric.
PART = (
    "box(120, 80, 10).fuse(box(20, 20, 30, V(100, 60, 0))).removeSplitter()"
    ".cut(cyl(0.75, 10, V(30, 20, 0))).cut(cyl(0.75, 10, V(30, 60, 0)))"
    ".cut(cyl(0.8, 10, V(3, 70, 0))).cut(cyl(3, 10, V(90, 40, 0)))"
)
SVG = "{http://www.w3.org/2000/svg}"


def _at(x, y):
    return {"x": mm(x), "y": mm(y)}


def _detail(hole_index, **over):
    return {
        "view_id": "det_a",
        "base_view": "top",
        "anchor": {"hole_index": hole_index},
        "radius_mm": 5.0,
        "ratio": 5,
        "label": "A",
        "position": _at(320, 100),
        **over,
    }


@pytest.fixture
def part(ex):  # noqa: F811
    """Position (x, y) -> hole index of the saved part."""
    holes = _solid(ex, "small", PART)
    return {tuple(round(c) for c in h["center_mm"][:2]): i for i, h in enumerate(holes)}


@pytest.fixture
def base(ex, part):  # noqa: F811
    """A 1:2 sheet with the top view."""
    sheet = {
        "sheet": "A3",
        "standard": "ISO",
        "projection": "third_angle",
        "scale": 0.5,
    }
    run(ex, "create_drawing", {"source_document": "small", **sheet}, None, "b0")
    top = {"view_id": "top", "direction": "top", "show_hidden": False}
    run(ex, "add_view", {**top, "position": _at(120, 200)}, "b0", "b1")
    from engineering.drawing_engine import plan_dimensions

    shape = ex.execute("inspect_shape", {}, source_document="small").data
    doc = "b1"
    for i, d in enumerate(plan_dimensions(shape, ["top"]).dimensions):
        p = {"dimension_id": d.id, "view_id": "top", "kind": d.kind}
        p |= {"axis": d.axis} if d.axis else {}
        p |= {"hole_index": d.hole_index} if d.hole_index is not None else {}
        run(ex, "add_dimension", p, doc, f"dim{i}")
        doc = f"dim{i}"
    return doc


def _export(ex, doc, name, fmt="SVG"):  # noqa: F811
    return ex.execute(
        "export_drawing", {"format": fmt, "name": name}, source_document=doc
    )


def _check(out):
    report = out.data if out.ok else out.error.details
    checks = {c["id"]: c for c in report["validation"]["checks"]}
    return checks["detail_det_a_scale_measured"]


def _widths(path, group):
    """Width in sheet mm of every polyline of a group, read by the test itself."""
    out = []
    for g in ET.parse(path).getroot().iter(f"{SVG}g"):
        if g.get("id") == group:
            for line in g.iter(f"{SVG}polyline"):
                xs = [float(p.split(",")[0]) for p in line.get("points").split()]
                out.append(max(xs) - min(xs))
    return out


def _polylines(path, group):
    """Points in sheet mm (Y down, as in the file) of every polyline of a group."""
    return [
        [tuple(map(float, p.split(","))) for p in line.get("points").split()]
        for g in ET.parse(path).getroot().iter(f"{SVG}g")
        if g.get("id") == group
        for line in g.iter(f"{SVG}polyline")
    ]


def _fit(points):
    """Least-squares circle through ``points``: center, diameter, largest distance of a point from it."""
    pts = points[:-1] if points[0] == points[-1] else points
    n = len(pts)
    mx, my = sum(x for x, _ in pts) / n, sum(y for _, y in pts) / n
    uv = [(x - mx, y - my, (x - mx) ** 2 + (y - my) ** 2) for x, y in pts]
    suu, svv = sum(u * u for u, _, _ in uv), sum(v * v for _, v, _ in uv)
    suv = sum(u * v for u, v, _ in uv)
    su, sv = sum(u * w for u, _, w in uv) / 2, sum(v * w for _, v, w in uv) / 2
    det = suu * svv - suv * suv
    u, v = (su * svv - sv * suv) / det, (sv * suu - su * suv) / det
    center = (mx + u, my + v)
    radius = math.sqrt(u * u + v * v + (suu + svv) / n)
    return center, 2 * radius, max(abs(math.dist(center, p) - radius) for p in pts)


def test_a_small_hole_at_1_2_is_drawn_at_5_1(ex, part, base) -> None:  # noqa: F811
    run(ex, "add_detail_view", _detail(part[30, 20]), base, "d")
    out = _export(ex, "d", "good")
    assert out.ok, out.error
    check = _check(out)
    assert check["status"] == "pass" and check["expected"] == 5
    assert check["measured"]["ratio_from_part"] == pytest.approx(5, rel=5e-3)
    assert check["measured"]["ratio_from_base"] == pytest.approx(5, rel=1e-2)
    assert check["measured"]["circle_offset_mm"] == pytest.approx(0, abs=0.01)
    # By hand: 1.5 x 5 = 7.5 mm in the detail, 1.5 / 2 = 0.75 mm in the base view, circle 5 x 2 / 2 = 5 mm.
    path = ex.workspace_root / "exports" / "good.svg"
    # The hole is a polygon in the file, so a circle is fitted to its points.
    (hole,) = _polylines(path, "view_det_a")
    center, diameter, off = _fit(hole)
    assert diameter == pytest.approx(7.5, abs=0.01)
    assert off <= 0.01
    # The detail sits at (320, 100) on an A3 sheet, 297 mm high; the file's Y runs down.
    assert center == pytest.approx((320, 297 - 100), abs=0.01)
    assert _widths(path, "detailcircle_det_a") == pytest.approx([5.0], abs=0.01)
    assert _widths(path, "view_det_a_border") == pytest.approx([50.0], abs=0.01)
    assert ">A (5:1)</text>" in path.read_text(encoding="utf-8")


def test_a_detail_near_the_edge_shows_the_edge(ex, part, base) -> None:  # noqa: F811
    """TechDraw's own border arcs are not part of the geometry; the plate's edge is."""
    run(ex, "add_detail_view", _detail(part[3, 70]), base, "d")
    out = _export(ex, "d", "edge")
    assert out.ok, out.error
    path = ex.workspace_root / "exports" / "edge.svg"
    # The hole, 1.6 x 5 = 8 mm wide, and one vertical line (width 0).
    assert sorted(_widths(path, "view_det_a")) == pytest.approx([0, 8.0], abs=0.01)


def _tamper(ex, source, target, change):  # noqa: F811
    """Change the saved detail view with FreeCAD and save it as another document."""
    folder = ex.workspace_root / "documents"
    script = ex.workspace_root / f"{target}.py"
    script.write_text(
        "import FreeCAD as App\n"
        f"doc = App.openDocument({str(folder / (source + '.FCStd'))!r})\n"
        "v = doc.getObject('view_det_a')\n"
        f"{change}\n"
        "doc.recompute()\n"
        f"doc.saveAs({str(folder / (target + '.FCStd'))!r})\n",
        encoding="utf-8",
    )
    subprocess.run(
        [str(ex.freecad_cmd), str(script)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=False,  # the saved file is the evidence, not the exit code
    )
    assert (folder / f"{target}.FCStd").is_file()


ANCHOR = "v.AnchorPoint = App.Vector(%s, %s, 0)"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        # The identical hole at (30, 60): same circle, same ratio, wrong feature.
        (ANCHOR % (-30, 20), "the detail circle is not on the feature"),
        # The 6 mm hole.
        (ANCHOR % (30, 0), "the detail circle is not on the feature"),
        # Beside the hole, by 0.5 mm.
        (ANCHOR % (-29.5, -20), "the detail circle is not on the feature"),
        ("v.Scale = 2", "the drawn ratio is not the declared ratio"),
        ("v.Scale = 2.5", "the drawn ratio is not the declared ratio"),
    ],
)
def test_a_wrong_feature_or_a_wrong_ratio_fails(
    ex,  # noqa: F811
    part,
    base,
    change,
    message,
) -> None:
    run(ex, "add_detail_view", _detail(part[30, 20]), base, "d")
    _tamper(ex, "d", "wrong", change)
    out = _export(ex, "wrong", "wrong")
    assert not out.ok and out.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    check = _check(out)
    assert check["status"] == "fail" and message in check["message"], check
    assert not (ex.workspace_root / "exports" / "wrong.svg").exists()


def test_the_tampering_itself_does_not_break_the_drawing(ex, part, base) -> None:  # noqa: F811
    run(ex, "add_detail_view", _detail(part[30, 20]), base, "d")
    _tamper(ex, "d", "same", ANCHOR % (-30, -20))
    assert _export(ex, "same", "same").ok


def test_pdf_and_dxf_and_a_section_on_the_same_sheet(ex, part, base) -> None:  # noqa: F811
    run(ex, "add_detail_view", _detail(part[30, 20]), base, "d")
    section = {
        "view_id": "sec_b",
        "base_view": "top",
        "cut": {"hole_index": part[90, 40], "axis": "y"},
        "label": "B",
        "position": _at(120, 80),
    }
    run(ex, "add_section_view", section, "d", "e")
    for fmt in ("SVG", "PDF", "DXF"):
        out = _export(ex, "e", "x", fmt)
        assert out.ok, out.error
        assert _check(out)["status"] == "pass"
    facts = read_dxf((ex.workspace_root / "exports" / "x.dxf").read_bytes())
    assert facts.entities > 0


def test_details_that_make_no_sense_are_refused(ex, part, base) -> None:  # noqa: F811
    hole = part[30, 20]
    front = {"view_id": "front", "direction": "front", "show_hidden": False}
    run(ex, "add_view", {**front, "position": _at(120, 90)}, base, "f")
    run(ex, "add_detail_view", _detail(hole), "f", "g")
    second = {"view_id": "det_b", "label": "B"}
    cases = [
        ("f", _detail(hole, base_view="front"), "hole_not_circle_in_view"),
        ("f", _detail(hole, radius_mm=0.75), "radius_too_small"),
        ("g", _detail(hole, **second), "base_view_has_detail"),
        ("g", _detail(hole, **second, base_view="det_a"), "base_view_not_plain"),
        ("g", _detail(hole, view_id="det_b", base_view="front"), "label_used"),
    ]
    for i, (source, params, reason) in enumerate(cases):
        out = ex.execute(
            "add_detail_view", params, source_document=source, document_name=f"no{i}"
        )
        assert not out.ok and out.error.details["reason"] == reason
    dim = {"dimension_id": "dd", "view_id": "det_a", "kind": "length", "axis": "x"}
    out = ex.execute("add_dimension", dim, source_document="g", document_name="no9")
    assert out.error.details["reason"] == "kind_not_on_this_view"
