"""F33 stage (a2): hidden lines. The mock's rule (hand-computed), the agreement of the two adapters on
the D-048 feature keys, and compatibility of the new data (old data loads, unknown keys refused).
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from engineering.drawing_engine.models import DrawingModel, ViewModel
from engineering.drawing_engine.synth import hidden_edges
from tests.unit.test_adapters import connected_freecad, mock
from tests.unit.test_drawing_adapters import MODULES, call, make
from tests.unit.test_drawing_engine import plate

D48_KEYS = (
    "drawing",
    "drawing_hidden_lines",
    "drawing_sections",
    "drawing_details",
    "drawing_dxf",
)


def test_front_view_shows_the_bore_walls_of_each_through_hole() -> None:
    # Flagship plate: 120 x 80 x 10, four Ø6 through holes at (10,10) (110,10) (10,70) (110,70), axis Z.
    # Front view (X horizontal, Z vertical), centered on (60, 5): each bore gives two hidden walls
    # at x = cx ± 3 running from z = 0 to z = 10.
    lines = hidden_edges(plate(), "front")
    assert len(lines) == 8
    assert [(-53.0, -5.0), (-53.0, 5.0)] in lines  # hole at x = 10, wall at x = 7
    assert [(-47.0, -5.0), (-47.0, 5.0)] in lines  # hole at x = 10, wall at x = 13


def test_a_hole_along_the_viewing_direction_has_no_hidden_walls() -> None:
    # Looking down Z (top view) the Z holes are circles: no hidden walls.
    assert hidden_edges(plate(), "top") == []
    assert hidden_edges(plate(), "isometric") == []


def test_mock_export_reports_hidden_counts_and_projection() -> None:
    m = mock(simulated=True)
    m.documents["plate"] = {"operations": ["create_box"]}
    m.inspections["plate"] = plate()
    doc = make(m)  # front and top views, show_hidden False
    out = call(m, "export_drawing", {"format": "SVG", "name": "off"}, doc)
    assert out.ok, out.error
    report = out.data["report"]
    assert report["projection"] == "third_angle"
    assert all(v["hidden_edge_count"] == 0 for v in report["views"])


def test_the_two_adapters_agree_on_the_d48_feature_keys() -> None:
    mock_features = mock(simulated=True).get_capabilities().data.features
    freecad_features = connected_freecad(MODULES).get_capabilities().data.features
    for key in D48_KEYS:
        assert mock_features[key] == freecad_features[key], key
    # Hidden lines (stage a2) and DXF (stage a3) are advertised; sections (b) and details (c) too.
    assert mock_features["drawing_hidden_lines"] is True
    assert freecad_features["drawing_hidden_lines"] is True
    assert (
        mock_features["drawing_dxf"] is True and freecad_features["drawing_dxf"] is True
    )
    assert mock_features["drawing_sections"] is True  # stage b
    assert freecad_features["drawing_sections"] is True
    assert mock_features["drawing_details"] is True  # stage c
    assert freecad_features["drawing_details"] is True


def test_f24_era_view_data_still_loads_without_the_new_fields() -> None:
    view = {
        "id": "front",
        "direction": "front",
        "scale": 1.0,
        "center_mm": (100.0, 100.0),
        "bounds": {"min": (-10.0, -5.0), "max": (10.0, 5.0)},
        "edges": [],
    }
    assert ViewModel.model_validate(view).hidden_edges == []


def test_unknown_view_keys_are_still_refused() -> None:
    view = {
        "id": "front",
        "direction": "front",
        "scale": 1.0,
        "center_mm": (100.0, 100.0),
        "bounds": {"min": (-10.0, -5.0), "max": (10.0, 5.0)},
        "hidden_lines": [],
    }
    with pytest.raises(ValidationError):
        ViewModel.model_validate(view)


def test_a_drawing_without_a_projection_key_loads_as_the_f24_fact() -> None:
    model = DrawingModel.model_validate(
        {
            "title": "t",
            "source_document": "plate",
            "source_sha256": "a" * 64,
            "sheet": "A3",
            "standard": "ISO",
            "scale": 1.0,
        }
    )
    assert model.projection == "third_angle"


def test_mock_hidden_lines_appear_only_when_asked() -> None:
    m = mock(simulated=True)
    m.documents["plate"] = {"operations": ["create_box"]}
    m.inspections["plate"] = plate()
    doc = make(m, show_hidden=True)
    out = call(m, "export_drawing", {"format": "SVG", "name": "on"}, doc)
    assert out.ok, out.error
    by_id = {v["id"]: v for v in out.data["report"]["views"]}
    assert (
        by_id["front"]["hidden_edge_count"] == 8
    )  # four through holes, two walls each
    assert (
        by_id["top"]["hidden_edge_count"] == 0
    )  # the holes are circles seen from the top
