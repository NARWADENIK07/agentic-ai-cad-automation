"""F33 Step 4 part 3: ``build_drawing`` on the mock adapter. The FreeCAD side is ``test_drawing_build_freecad.py``."""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path

import pytest

from cad_adapters.base import OperationRequest
from common.errors import CADError, ErrorCode
from engineering.drawing_engine import build
from engineering.drawing_engine.build import STAGES, build_drawing, plan_sheet
from engineering.drawing_engine.plan import plan_dimensions
from engineering.drawing_engine.spec import DrawingSpec
from tests.unit.test_adapters import mock
from tests.unit.test_drawing_engine import plate

FIELDS = {
    "title": "Mounting plate",
    "drawing_number": "SAMPLE-001",
    "revision": "A",
    "legal_owner": "Sample organization",
    "creator": "Sample user",
    "document_type": "Part drawing",
    "date_of_issue": "2026-12-23",
}
VIEWS = [
    {"id": "v_front", "kind": "orthographic", "direction": "front", "show_hidden": True},
    {"id": "v_top", "kind": "orthographic", "direction": "top", "show_hidden": False},
    {"id": "v_left", "kind": "orthographic", "direction": "left", "show_hidden": True},
    {"id": "iso", "kind": "isometric", "direction": "isometric", "show_hidden": False},
    {
        "id": "sec_a", "kind": "section", "base_view": "v_top", "show_hidden": False,
        "cut": {"axis": "y", "feature": "hole_0"}, "label": "A",
    },
    {
        "id": "det_b", "kind": "detail", "base_view": "v_top", "show_hidden": False,
        "anchor": "hole_3", "radius_mm": 8.0, "scale": 2.0, "label": "B",
    },
]  # fmt: skip


def flagship_spec(source: Path, **over) -> DrawingSpec:
    data = {
        "drawing_spec_version": "1",
        "source_document": "plate",
        "source_revision_id": "rev_" + "1" * 32,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "standard": "ISO",
        "projection": "first_angle",
        "sheet": "A3",
        "scale": "auto",
        "views": VIEWS,
        "title_block": FIELDS,
        "notes": ["Remove burrs and sharp edges.", "All holes Ø8 through."],
    }
    return DrawingSpec.model_validate({**data, **over})


@pytest.fixture
def source(tmp_path) -> Path:
    path = tmp_path / "plate.FCStd"
    path.write_bytes(b"the stored revision")
    return path


def _plate(order=(0, 2, 1, 3)) -> dict:
    """The flagship part: Ø8, holes in the order FreeCAD measures them (along Y first)."""
    data = plate()
    holes = data["body"]["holes"]
    data["body"]["holes"] = [{**holes[k], "diameter_mm": 8.0} for k in order]
    return data


def _adapter(part: dict | None = None):
    m = mock(simulated=True, export_formats=["FCStd"])
    m.inspections["plate"] = part or _plate()
    return m


@pytest.fixture
def adapter():
    return _adapter()


def ungrouped(monkeypatch) -> None:
    """From here on drawings are built as before D-056: one diameter and two positions for every hole."""
    monkeypatch.setattr(build, "plan_grouped_dimensions", plan_dimensions)


def _operations(adapter) -> list[OperationRequest]:
    return [o for o in adapter.recorded if o.operation != "inspect_shape"]


def _refused(spec, adapter, source) -> CADError:
    with pytest.raises(CADError) as err:
        build_drawing(spec, adapter, source)
    return err.value


def test_the_flagship_is_built_from_a_spec(source, adapter) -> None:
    spec, stages = flagship_spec(source), []
    result = build_drawing(spec, adapter, source, on_stage=stages.append)
    assert tuple(stages) == STAGES
    assert result.validation["status"] == "pass"
    assert result.layout.scale == 1.0 and result.report["scale"] == 1.0
    assert result.spec_hash == spec.spec_hash
    ids = {c["id"] for c in result.validation["checks"]}
    assert {
        "section_sec_a_hatch_area",
        "detail_det_b_scale_measured",
        "dimension_labels_clear",
        "titleblock_fields",
        "projection_arrangement",
        "view_v_top_center_marks",
    } <= ids
    kinds = [d["kind"] for d in result.report["dimensions"]]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        "length": 3, "diameter": 1, "position": 4, "depth": 1,  # grouped since D-056
    }  # fmt: skip


def test_the_order_of_the_operations_is_the_specs(source, adapter) -> None:
    build_drawing(flagship_spec(source), adapter, source)
    names = [o.operation for o in _operations(adapter)]
    assert names == [
        "create_drawing",
        *["add_view"] * 4,
        "add_section_view",
        "add_detail_view",
        *["add_dimension"] * 9,
        *["add_annotation"] * 3,  # center marks on the top view, two notes
        "set_title_block",
        "export_drawing",
    ]
    created = _operations(adapter)[0].params
    assert created["scale"] == 1.0  # never "auto": the adapter would ignore the notes


def test_every_step_reads_the_document_the_step_before_wrote(source, adapter) -> None:
    result = build_drawing(flagship_spec(source), adapter, source, prefix="job7")
    steps = _operations(adapter)
    for before, after in zip(steps, steps[1:]):
        assert after.source.name == before.target_name
    assert result.document == steps[-2].target_name
    assert all(o.target_name.startswith("job7_") for o in steps[:-1])


def test_the_same_spec_gives_the_same_drawing(source) -> None:
    results = []
    for _ in range(2):
        m = _adapter()
        results.append(build_drawing(flagship_spec(source), m, source))
    assert results[0].preview_sha256 == results[1].preview_sha256
    assert results[0].layout == results[1].layout


def test_a_persons_position_is_used(source, adapter) -> None:
    centers = build_drawing(flagship_spec(source), adapter, source).layout.centers
    moved = (centers["iso"][0] - 5, centers["iso"][1] - 5)
    again = _adapter()
    spec = flagship_spec(source, scale=1.0, layout={"iso": moved})
    assert build_drawing(spec, again, source).layout.centers["iso"] == moved


def _without(field: str) -> dict:
    return {k: v for k, v in FIELDS.items() if k != field}


def _views(index: int, **over) -> list[dict]:
    return [{**v, **over} if i == index else v for i, v in enumerate(VIEWS)]


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({"title_block": {}}, "missing_title_field"),
        ({"title_block": _without("drawing_number")}, "missing_title_field"),
        ({"title_block": {**FIELDS, "drawing_number": "  "}}, "missing_title_field"),
        ({"title_block": {**FIELDS, "scale": "1:1"}}, "unknown_title_field"),
        ({"title_block": {**FIELDS, "source_part": "other"}}, "unknown_title_field"),
        ({"title_block": {**FIELDS, "date_of_issue": "23.12.2026"}}, "bad_title_field"),
        ({"notes": ["x"] * 11}, "bad_note"),
        ({"views": [*VIEWS, {**VIEWS[0], "id": "again"}]}, "duplicate_direction"),
        ({"views": _views(4, base_view="iso")}, "base_view_not_plain"),
        ({"views": _views(4, base_view="v_front")}, "base_view_not_edge_on"),
        ({"views": _views(4, show_hidden=True)}, "hidden_lines_not_available"),
        ({"views": _views(5, scale=3.0)}, "detail_ratio"),
    ],
)  # fmt: skip
def test_a_bad_spec_is_refused_before_any_cad_call(source, adapter, over, reason):
    error = _refused(flagship_spec(source, **over), adapter, source)
    assert error.code == ErrorCode.INVALID_PARAMETERS
    assert error.details["reason"] == reason
    assert adapter.recorded == [] and "plate" not in adapter.documents


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({"views": _views(4, cut={"axis": "y", "feature": "hole_9"})}, "unknown_feature"),
        ({"views": _views(5, anchor="pad_1")}, "unknown_feature"),
        ({"scale": 2.0}, "ratio_not_larger"),
        ({"sheet": "A4", "scale": 1.0}, "views_do_not_fit"),
        ({"scale": 1.0, "layout": {"iso": (5.0, 5.0)}}, "view_outside_sheet"),
        ({"layout": {"ghost": (100.0, 100.0)}}, "unknown_view"),
    ],
)  # fmt: skip
def test_what_does_not_suit_the_part_is_refused_before_a_drawing_exists(
    source, adapter, over, reason
) -> None:
    error = _refused(flagship_spec(source, **over), adapter, source)
    assert error.code == ErrorCode.INVALID_PARAMETERS
    assert error.details["reason"] == reason
    assert _operations(adapter) == []


def test_auto_scale_stays_below_the_detail_ratio(source) -> None:
    # On A0 the plate alone would be 2:1 or larger, but its detail is 2:1.
    spec = flagship_spec(source, sheet="A0")
    assert plan_sheet(spec, plate()).layout.scale == 1.0
    plain = flagship_spec(source, sheet="A0", views=VIEWS[:5])
    assert plan_sheet(plain, plate()).layout.scale >= 2.0


def test_a_source_that_is_not_the_asked_revision_is_refused(source, adapter) -> None:
    spec = flagship_spec(source)
    source.write_bytes(b"another revision")
    error = _refused(spec, adapter, source)
    assert error.code == ErrorCode.CONFLICT
    assert error.details["reason"] == "source_checksum"
    assert adapter.documents == {}


def test_a_source_changed_during_the_build_gives_no_result(source, adapter) -> None:
    def tamper(stage: str) -> None:
        if stage == "export":
            source.write_bytes(b"changed")

    with pytest.raises(CADError) as err:
        build_drawing(flagship_spec(source), adapter, source, on_stage=tamper)
    assert err.value.details == {"reason": "source_checksum", "stage": "export"}


@pytest.mark.parametrize(
    ("operation", "stage"),
    [
        ("add_section_view", "sections"),
        ("add_detail_view", "details"),
        ("add_dimension", "dimensions"),
        ("set_title_block", "title_block"),
        ("export_drawing", "export"),
    ],
)
def test_a_failed_step_stops_the_build_and_keeps_its_code(
    source, adapter, operation, stage
) -> None:
    adapter.inject_failure(operation, ErrorCode.EXECUTION_TIMEOUT)
    error = _refused(flagship_spec(source), adapter, source)
    assert error.code == ErrorCode.EXECUTION_TIMEOUT and error.retryable
    assert (error.details["operation"], error.details["stage"]) == (operation, stage)
    assert adapter.recorded[-1].operation == operation


def test_a_check_that_warns_gives_a_result_with_status_warn(
    source, monkeypatch
) -> None:
    # A drawing without grouped callouts, holes along X first: the equal 10.00 (and 70.00) positions are drawn
    # side by side and their texts overlap.
    ungrouped(monkeypatch)
    adapter = _adapter(_plate(order=(0, 1, 2, 3)))
    result = build_drawing(flagship_spec(source), adapter, source)
    assert result.validation["status"] == "warn"
    warned = [c for c in result.validation["checks"] if c["status"] == "warn"]
    assert [c["id"] for c in warned] == ["dimension_labels_clear"]
    assert warned[0]["measured"] == [
        ["dim_hole_0_y", "dim_hole_1_y"],
        ["dim_hole_2_y", "dim_hole_3_y"],
    ]


@pytest.mark.parametrize("checks", [[], [{"id": "x", "status": "fail"}]])
def test_an_adapter_that_claims_success_without_passing_checks_is_not_believed(
    source, adapter, monkeypatch, checks
) -> None:
    real = adapter.execute_operation

    def lies(request):
        out = real(request)
        if request.operation != "export_drawing":
            return out
        claim = {"status": "pass", "checks": checks}
        return out.model_copy(update={"data": {**out.data, "validation": claim}})

    monkeypatch.setattr(adapter, "execute_operation", lies)
    error = _refused(flagship_spec(source), adapter, source)
    assert error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED


def test_stopping_between_stages_leaves_no_result(source, adapter) -> None:
    class Stop(Exception):
        pass

    def stop(stage: str) -> None:
        if stage == "sections":
            raise Stop

    with pytest.raises(Stop):
        build_drawing(flagship_spec(source), adapter, source, on_stage=stop)
    assert "add_section_view" not in [o.operation for o in adapter.recorded]


def test_the_module_imports_no_database_and_no_cad_library() -> None:
    tree = ast.parse(Path(build.__file__).read_text(encoding="utf-8"))
    names = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}  # fmt: skip
    roots = {str(n).split(".")[0] for n in names}
    assert not roots & {"backend", "sqlalchemy", "storage", "FreeCAD", "cad_engine"}


@pytest.mark.parametrize("standard", ["ISO", "ASME"])
def test_a_third_angle_sheet_with_notes_is_built(source, adapter, standard) -> None:
    """The isometric view is placed right below the notes; its rounded center (0.001 mm) is not a refusal."""
    spec = flagship_spec(source, standard=standard, projection="third_angle")
    assert spec.notes
    assert build_drawing(spec, adapter, source).validation["status"] == "pass"
