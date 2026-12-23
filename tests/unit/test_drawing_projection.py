"""K-2 (D-057): the projection is suggested per standard, stated on every new sheet, and checked against the views."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from cad_engine.schemas.drawing import normalize_drawing_params
from engineering.drawing_engine import (
    auto_scale,
    layout_views,
    plan_dimensions,
    render_pdf,
    render_svg,
)
from engineering.drawing_engine.labels import boxes_meet, text_box
from engineering.drawing_engine.models import SHEET_SIZES_MM, DrawingModel, frame_rect
from engineering.drawing_engine.pdf import read_pdf
from engineering.drawing_engine.primitives import WIDE_CHAR, build_primitives
from engineering.drawing_engine.standards import (
    default_projection,
    projection_allowed,
    projection_label,
)
from engineering.drawing_engine.synth import synthesize_drawing
from engineering.drawing_engine.verify import arrangement_checks, export_refusal
from tests.unit.test_adapters import mock
from tests.unit.test_drawing_adapters import call, pos
from tests.unit.test_drawing_build import _adapter, build_drawing, flagship_spec
from tests.unit.test_drawing_engine import plate

SIZE = (120, 80, 10)
BOTH = ("first_angle", "third_angle")


def test_iso_suggests_first_angle_and_asme_third_angle() -> None:
    assert default_projection("ISO") == "first_angle"
    assert default_projection("ASME") == "third_angle"
    for standard in ("ISO", "ASME"):
        assert projection_allowed(standard, default_projection(standard))


def test_a_request_still_has_to_state_the_projection() -> None:
    sheet = {"source_document": "plate", "sheet": "A3", "standard": "ISO", "scale": 1.0}
    with pytest.raises(ValidationError):
        normalize_drawing_params("create_drawing", sheet)
    with pytest.raises(TypeError):
        auto_scale("A3", SIZE, ["front", "top"])


@pytest.mark.parametrize("sheet", ["A4", "A3", "A2"])
@pytest.mark.parametrize(
    "views", [["front", "top"], ["front", "top", "right"], ["top"]]
)
def test_the_automatic_scale_does_not_depend_on_the_projection(sheet, views) -> None:
    for size in ((120, 80, 10), (400, 300, 50), (20, 200, 40), (60, 20, 120)):
        first, third = (auto_scale(sheet, size, views, 3, projection=p) for p in BOTH)
        assert first == third, size


# ---- what must not change ---------------------------------------------------------------------
F24 = {  # SVG and PDF made by the code of the tag F32-done, before any F33 change
    ("front", "top"): (1.0, "3096ed5db87f81c66c85f03e90cb428a04aa38722a708757eef886a3a6e1b923", "35b4ffdbaa21eb09ae51cc47c57b29653d82dabc5c0870970e3f71196efe05d7"),
    ("front", "top", "right"): (0.5, "3d9204f834b1d41b3cb21c1a0c524230857afb0102b3a83034a2f9228d656cd1", "5c20e5497f2bf1bb17a8dde1db1917b91ee6c52cd6a4a11285baeb607631e660"),
}  # fmt: skip


def _f24(views=("front", "top"), scale=1.0) -> DrawingModel:
    places = layout_views("A3", SIZE, list(views), scale, 5, projection="third_angle")
    model, _ = synthesize_drawing(
        plate(), title="Mounting plate", source_document="plate", source_sha256="a" * 64,
        sheet="A3", standard="ISO", scale=scale, view_positions=places,
    )  # fmt: skip
    return model


@pytest.mark.parametrize("views", F24)
def test_data_without_a_stated_projection_is_drawn_as_f24_drew_it(views) -> None:
    scale, svg, pdf = F24[views]
    model = _f24(views, scale)
    assert model.projection_stated is False and model.projection == "third_angle"
    assert hashlib.sha256(render_svg(model).encode()).hexdigest() == svg
    assert hashlib.sha256(render_pdf(model)).hexdigest() == pdf
    assert "PROJECTION" not in render_svg(model)
    # Stored JSON has no such key; it loads, and the key survives a round trip.
    stored = model.model_dump(mode="json")
    del stored["projection_stated"]
    assert DrawingModel.model_validate(stored) == model
    again = model.model_copy(update={"projection_stated": True})
    assert DrawingModel.model_validate_json(again.model_dump_json()).projection_stated


@pytest.mark.parametrize(
    ("projection", "svg"),
    [
        ("first_angle", "dc4cb2684e08d0960e7601dd307229162812abf28541722ee5cd95973b1b766e"),
        ("third_angle", "0cb9369afd653d56c898d0ad2e6d33acb10693a760061cc79a59d3acd57031e7"),
    ],
)  # fmt: skip
def test_the_app_sheet_did_not_change(tmp_path, projection, svg) -> None:
    """Hashes made by commit a2cd022, before D-057: these sheets have a title block that states the projection."""
    source = tmp_path / "plate.FCStd"
    source.write_bytes(b"the stored revision")
    result = build_drawing(flagship_spec(source, projection=projection), _adapter(), source)  # fmt: skip
    assert result.preview_sha256 == svg


# ---- the label ----------------------------------------------------------------------------------
@pytest.mark.parametrize("sheet", SHEET_SIZES_MM)
@pytest.mark.parametrize("projection", BOTH)
def test_the_label_is_inside_the_frame_and_clear_of_the_other_texts(
    sheet, projection
) -> None:
    model = _f24().model_copy(
        update={"sheet": sheet, "projection": projection, "projection_stated": True}
    )
    label = projection_label(projection)
    texts = [t for t in build_primitives(model).texts if t.group == "titleblock"]
    (own,) = [t for t in texts if t.text == label]
    width = len(label) * WIDE_CHAR * own.size_mm
    x0, y0, x1, _ = frame_rect(sheet)
    _, low, _, high = text_box(own.x, own.y, label, own.size_mm, own.anchor)
    box = (own.x, low, own.x + width, high)
    assert x0 < box[0] and box[2] < x1 and y0 < box[1]
    for t in texts:
        if t is not own:
            assert not boxes_meet(
                box, text_box(t.x, t.y, t.text, t.size_mm, t.anchor)
            ), t.text
    assert f">{label}<" in render_svg(model)
    assert label in read_pdf(render_pdf(model))["text"]


# ---- the check, through the operations -----------------------------------------------------------
def _plain(stated: str, drawn: str, standard="ISO", views=("front", "top", "right")):
    """A sheet without a title block, made with the protocol operations on the mock."""
    m = mock(simulated=True)
    m.documents["plate"] = {"operations": ["create_box"]}
    m.inspections["plate"] = plate()
    places = layout_views("A3", SIZE, list(views), 1.0, 5, projection=drawn)
    head = {"source_document": "plate", "sheet": "A3", "standard": standard, "projection": stated, "scale": 1.0}  # fmt: skip
    doc, steps = None, [("create_drawing", head)]
    steps += [
        ("add_view", {"view_id": v, "direction": v, "show_hidden": False, "position": pos(*places[v])})
        for v in views
    ]  # fmt: skip
    steps += [
        ("add_dimension", {"dimension_id": d.id, "view_id": d.view, "kind": d.kind,
                           **({"axis": d.axis} if d.axis else {}),
                           **({"hole_index": d.hole_index} if d.hole_index is not None else {})})
        for d in plan_dimensions(plate(), list(views)).dimensions
    ]  # fmt: skip
    for i, (name, params) in enumerate(steps):
        out = call(m, name, params, doc, f"s{i}")
        assert out.ok, out.error
        doc = f"s{i}"
    return lambda fmt: call(
        m, "export_drawing", {"format": fmt, "name": f"x_{fmt}"}, doc
    )


@pytest.mark.parametrize("projection", BOTH)
def test_a_plain_sheet_that_is_right_is_exported(projection) -> None:
    export = _plain(projection, projection)
    for fmt in ("SVG", "PDF", "DXF"):
        out = export(fmt)
        assert out.ok, out.error
        checks = {c["id"]: c["status"] for c in out.data["validation"]["checks"]}
        assert checks["projection_arrangement"] == "pass"
        warnings = {w.code: w.message for w in out.warnings}
        assert ("DXF_OMITS_PROJECTION" in warnings) == (fmt == "DXF")
        assert out.data["report"].get("dxf_projection") is (False if fmt == "DXF" else None)  # fmt: skip
    assert projection_label(projection) in warnings["DXF_OMITS_PROJECTION"]


@pytest.mark.parametrize(
    ("stated", "drawn", "message"),
    [
        (
            "first_angle", "third_angle",
            "The sheet states FIRST ANGLE PROJECTION, but its views are drawn as THIRD ANGLE PROJECTION: 'top' is "
            "above the front view, 'right' is right of the front view. To fix it, place 'top' below the front view, "
            "'right' left of the front view, or make the drawing again with the projection third_angle.",
        ),
        (
            "third_angle", "first_angle",
            "The sheet states THIRD ANGLE PROJECTION, but its views are drawn as FIRST ANGLE PROJECTION: 'top' is "
            "below the front view, 'right' is left of the front view. To fix it, place 'top' above the front view, "
            "'right' right of the front view, or make the drawing again with the projection first_angle.",
        ),
    ],
)  # fmt: skip
def test_a_mismatch_is_refused_and_the_message_says_what_and_how(
    stated, drawn, message
) -> None:
    export = _plain(stated, drawn)
    for fmt in ("SVG", "PDF", "DXF"):
        out = export(fmt)
        assert not out.ok and out.error.code == "GEOMETRY_VALIDATION_FAILED"
        assert out.error.message == message


def test_asme_is_never_told_to_use_first_angle() -> None:
    message = _plain("third_angle", "first_angle", standard="ASME")("SVG").error.message
    assert "make the drawing again" not in message
    assert message.endswith("ASME allows only third-angle.")


def _moved(model: DrawingModel, **centers) -> DrawingModel:
    views = [v.model_copy(update={"center_mm": centers.get(v.id, v.center_mm)}) for v in model.views]  # fmt: skip
    return model.model_copy(update={"views": views, "projection_stated": True})


def test_views_that_match_neither_projection_are_named() -> None:
    model = _f24(("front", "top", "right"), 0.5)
    front = next(v for v in model.views if v.id == "front").center_mm
    (check,) = arrangement_checks(_moved(model, right=(front[0] - 90, front[1])))
    assert check["status"] == "fail"
    assert (
        "drawn as neither first nor third angle: 'right' is left of" in check["message"]
    )
    assert "make the drawing again" not in check["message"]
    (level,) = arrangement_checks(_moved(model, top=(front[0], front[1])))
    assert "'top' is level with the front view" in level["message"]


def test_other_failed_checks_are_still_named() -> None:
    wrong = {
        "id": "projection_arrangement",
        "status": "fail",
        "message": "Stated and drawn differ.",
    }
    other = {"id": "sheet_fit_top", "status": "fail", "message": ""}
    assert (
        export_refusal([wrong, other])
        == "Stated and drawn differ. Other failed checks: sheet_fit_top"
    )
    assert (
        export_refusal([other]) == "The drawing does not match the part: sheet_fit_top"
    )


def test_the_example_states_the_projection_it_draws() -> None:
    root = Path(__file__).parents[2] / "examples" / "drawing_roundtrip"
    assert json.loads((root / "input.json").read_text(encoding="utf-8"))
    text = (root / "run.py").read_text(encoding="utf-8")
    assert 'PROJECTION = "first_angle"' in text and "third_angle" not in text
