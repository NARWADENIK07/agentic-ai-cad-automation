"""CAD-IR v0.1 models, feature graph, serialization and translator (F06)."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from cad_ir import dumps, loads, parse_cad_ir
from cad_ir.feature_graph import FeatureGraphError, topological_order
from cad_ir.serialization.schema import SCHEMA_PATH, render
from cad_ir.translators.to_operations import build_report, translate_to_operations
from common.errors import CADError, ErrorCode

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "cad_ir"


def fixture(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def mm(v):
    return {"value": v, "unit": "mm"}


def invalid(data) -> CADError:
    with pytest.raises(CADError) as info:
        parse_cad_ir(data)
    assert info.value.code == ErrorCode.CAD_IR_INVALID
    return info.value


def reasons(err: CADError) -> str:
    return " | ".join(p["reason"] for p in err.details["problems"])


def feature(data, fid):
    return next(f for f in data["features"] if f["id"] == fid)


# ------------------------------------------------------------ flagship plate
def test_plate_positions_null_blocks_the_hole_feature():
    ir = parse_cad_ir(fixture("mounting_plate_positions_null"))
    holes = next(f for f in ir.features if f.id == "mount_holes")
    assert holes.status == "blocked_missing_parameters"
    assert holes.blocked_by == ["field:positions"]
    report = build_report(ir)
    assert not report.ok
    assert [f.feature_id for f in report.blocked] == ["mount_holes"]
    assert (
        report.operations[-1].feature_id == "base_pad"
    )  # nothing invented for the holes
    with pytest.raises(CADError) as info:
        translate_to_operations(ir)
    assert info.value.code == ErrorCode.CLARIFICATION_REQUIRED
    assert info.value.details["missing"] == {"mount_holes": ["field:positions"]}


def test_plate_with_positions_translates_in_dependency_order():
    report = translate_to_operations(loads((FIX / "mounting_plate.json").read_text()))
    assert [(o.step, o.operation, o.feature_id) for o in report.operations] == [
        (0, "create_sketch", "base_sketch"),
        (1, "add_pad", "base_pad"),
        (2, "add_hole", "mount_holes"),
    ]
    assert [f.status for f in report.features] == ["translated"] * 3
    sketch = report.operations[0].params
    assert [c["name"] for c in sketch["constraints"] if c["type"] == "distance"] == [
        "plate_length",
        "plate_width",
    ]
    assert len(report.operations[2].params["positions"]) == 4


def test_golden_operations_fixture():
    report = translate_to_operations(loads((FIX / "mounting_plate.json").read_text()))
    golden = json.loads((FIX / "mounting_plate.operations.json").read_text())
    assert report.model_dump(mode="json") == golden


def test_null_parameter_value_blocks_every_feature_that_references_it():
    data = fixture("mounting_plate")
    next(p for p in data["parameters"] if p["id"] == "plate_thickness").update(
        value=None, confirmed=False
    )
    ir = parse_cad_ir(data)
    assert (
        feature(ir.model_dump(), "base_pad")["status"] == "blocked_missing_parameters"
    )
    report = build_report(ir)
    holes = next(f for f in report.features if f.feature_id == "mount_holes")
    assert holes.blocked_by == ["feature:base_pad"]
    assert report.approval_blockers == ["plate_thickness"]


def test_stored_ready_status_is_recomputed():
    data = fixture("mounting_plate_positions_null")
    feature(data, "mount_holes")["status"] = "ready"
    assert parse_cad_ir(data).features[2].status == "blocked_missing_parameters"


# -------------------------------------------------------------- graph rules
def test_cycle_is_rejected():
    data = fixture("mounting_plate")
    feature(data, "base_sketch")["depends_on"] = ["mount_holes"]
    assert "cycle" in reasons(invalid(data))


def test_self_dependency_is_a_cycle():
    data = fixture("mounting_plate")
    feature(data, "base_pad")["depends_on"] = ["base_pad", "base_sketch"]
    assert "cycle" in reasons(invalid(data))


def test_dangling_reference_is_rejected():
    data = fixture("mounting_plate")
    feature(data, "base_pad")["depends_on"] = ["base_sketch", "ghost"]
    assert "unknown feature 'ghost'" in reasons(invalid(data))


def test_dangling_parameter_ref_is_rejected():
    data = fixture("mounting_plate")
    feature(data, "base_pad")["parameters"]["length"] = {"ref": "nope"}
    assert "unknown parameter 'nope'" in reasons(invalid(data))


def test_input_must_be_a_dependency_and_ids_are_unique():
    data = fixture("mounting_plate")
    feature(data, "base_pad")["depends_on"] = []
    assert "depends_on" in reasons(invalid(data))
    data = fixture("mounting_plate")
    data["parameters"][0]["id"] = "base_pad"
    assert "duplicate id" in reasons(invalid(data))


def test_topological_order_is_stable_and_dependencies_first():
    deps = {"c": ["a"], "a": [], "b": [], "d": ["c", "b"]}
    assert topological_order(deps) == ["a", "c", "b", "d"]
    with pytest.raises(FeatureGraphError) as info:
        topological_order({"a": ["b"], "b": ["a"]})
    assert info.value.kind == "cycle"


# ---------------------------------------------------------------- rules
def test_critical_parameter_may_not_be_default_sourced():
    data = fixture("mounting_plate")
    data["parameters"][0]["source"] = "default"
    assert "may not have source 'default'" in reasons(invalid(data))
    data["parameters"][0]["critical"] = False  # a non-critical default is allowed
    assert parse_cad_ir(data).parameters[0].source == "default"


def test_unknown_value_cannot_be_confirmed():
    data = fixture("mounting_plate")
    data["parameters"][0].update(value=None, confirmed=True)
    assert "cannot be confirmed" in reasons(invalid(data))


def test_unconfirmed_parameters_block_approval():
    data = fixture("mounting_plate")
    data["parameters"][1]["confirmed"] = False
    assert parse_cad_ir(data).approval_blockers() == ["plate_width"]


def test_units_are_normalized_and_required():
    data = fixture("mounting_plate")
    data["parameters"][0].update(value=12, unit="cm", tolerance=0.1)
    p = parse_cad_ir(data).parameters[0]
    assert (p.value, p.unit, p.tolerance) == (
        pytest.approx(120),
        "mm",
        pytest.approx(1.0),
    )
    data["parameters"][0]["unit"] = "furlong"
    assert "not accepted" in reasons(invalid(data))
    del data["parameters"][0]["unit"]
    assert "unit" in invalid(data).details["problems"][0]["path"]


def test_bare_number_without_unit_in_a_feature_fails_translation_loudly():
    data = fixture("mounting_plate")
    feature(data, "base_pad")["parameters"]["length"] = 10
    with pytest.raises(CADError) as info:
        build_report(parse_cad_ir(data))
    assert info.value.code == ErrorCode.CAD_IR_INVALID
    assert info.value.details["feature_id"] == "base_pad"


def test_positions_need_a_coordinate_system():
    data = fixture("mounting_plate")
    del feature(data, "mount_holes")["coordinate_system"]
    assert "coordinate_system" in reasons(invalid(data))
    data = fixture("mounting_plate")
    feature(data, "mount_holes")["coordinate_system"] = "cs_missing"
    assert "unknown coordinate system" in reasons(invalid(data))


def test_unknown_parameter_key_is_rejected_not_dropped():
    data = fixture("mounting_plate")
    feature(data, "base_pad")["parameters"]["lenght"] = mm(5)
    assert "unknown parameter" in reasons(invalid(data))


# ---------------------------------------------------------- serialization
def test_unknown_field_rejected_but_x_extensions_preserved():
    data = fixture("mounting_plate")
    data["parameters"][0]["tolerence"] = 0.1
    assert "unknown field" in reasons(invalid(data))
    data = fixture("mounting_plate")
    data["parameters"][0]["x_note"] = {"anything": [1, 2]}
    data["x_producer"] = "test"
    again = loads(dumps(parse_cad_ir(data)))
    assert again.parameters[0].model_dump()["x_note"] == {"anything": [1, 2]}
    assert again.model_dump()["x_producer"] == "test"


def test_wrong_schema_version_and_bad_json():
    data = fixture("mounting_plate")
    data["schema_version"] = (
        "0.4"  # 0.3 is a part since F38; 0.2 is the assembly schema since F23; a part document claiming it is a different error
    )
    assert "schema_version" in invalid(data).details["problems"][0]["path"]
    with pytest.raises(CADError) as info:
        loads("{nope")
    assert info.value.code == ErrorCode.CAD_IR_INVALID


def test_round_trip_is_stable():
    for name in ("mounting_plate", "mounting_plate_positions_null"):
        ir = parse_cad_ir(fixture(name))
        text = dumps(ir)
        assert dumps(loads(text)) == text
        assert loads(text) == ir


def test_committed_json_schema_is_current():
    assert SCHEMA_PATH.read_text(encoding="utf-8") == render(), (
        "run: python -m cad_ir.serialization.schema"
    )
    schema = json.loads(render())
    assert schema["properties"]["schema_version"]["const"] == "0.1"


# ------------------------------------------------------------- translator
def plate_with(*extra_features, **tweaks):
    data = fixture("mounting_plate")
    data["features"].extend(extra_features)
    return data


def test_fillet_and_chamfer_translate_natively():
    data = fixture("mounting_plate")
    data["features"] += [
        {"id": "edge_fillet", "type": "fillet", "depends_on": ["mount_holes"],
         "parameters": {"selector": {"kind": "parallel_to_axis", "axis": "Z", "expected_count": 4}, "radius": mm(3)}},
        {"id": "top_chamfer", "type": "chamfer", "depends_on": ["edge_fillet"],
         "parameters": {"selector": {"kind": "bbox_corner", "x": "min", "y": "min", "z": "max"}, "size": mm(1)}},
    ]  # fmt: skip
    report = translate_to_operations(parse_cad_ir(data))
    assert [o.operation for o in report.operations][-2:] == [
        "create_fillet",
        "create_chamfer",
    ]
    assert {f.feature_id: f.status for f in report.features}["edge_fillet"] == "native"


def test_pocket_and_circle_sketch_and_limited_status():
    data = fixture("mounting_plate")
    data["features"] += [
        {"id": "boss_sketch", "type": "circle_sketch", "coordinate_system": "cs_plate",
         "parameters": {"center": {"x": mm(60), "y": mm(40)}, "radius": mm(5), "plane_offset": {"ref": "plate_thickness"}}},
        {"id": "boss_pocket", "type": "pocket", "inputs": ["boss_sketch"], "depends_on": ["boss_sketch", "mount_holes"],
         "parameters": {"length": mm(2)}},
    ]  # fmt: skip
    report = translate_to_operations(parse_cad_ir(data))
    status = {f.feature_id: f for f in report.features}
    assert status["boss_sketch"].status == "limited"
    assert "pinned" in status["boss_sketch"].notes[0]
    assert [o.operation for o in report.operations][-2:] == [
        "create_sketch",
        "add_pocket",
    ]


def test_square_sketch_reuses_one_dimension_with_an_equal_constraint():
    data = fixture("mounting_plate")
    feature(data, "base_sketch")["parameters"]["height"] = {"ref": "plate_length"}
    sketch = translate_to_operations(parse_cad_ir(data)).operations[0].params
    assert [c["type"] for c in sketch["constraints"]] == ["fix", "distance", "equal"]


def test_unsupported_type_fails_loudly():
    data = fixture("mounting_plate")
    data["features"].append(
        {
            "id": "spin",
            "type": "revolve",
            "depends_on": ["base_pad"],
            "parameters": {"angle": 90},
        }
    )
    ir = parse_cad_ir(data)
    assert ir.features[-1].status == "unsupported"
    with pytest.raises(CADError) as info:
        translate_to_operations(ir)
    assert info.value.code == ErrorCode.CAPABILITY_UNSUPPORTED
    assert info.value.details["features"][0]["id"] == "spin"


def test_fillet_without_a_solid_or_branching_history_is_unsupported():
    data = fixture("mounting_plate")
    data["features"] = [data["features"][0]] + [
        {"id": "lonely", "type": "fillet", "depends_on": ["base_sketch"],
         "parameters": {"selector": {"kind": "parallel_to_axis", "axis": "Z"}, "radius": mm(2)}},
    ]  # fmt: skip
    report = build_report(parse_cad_ir(data))
    assert report.features[-1].status == "unsupported"
    data = fixture("mounting_plate")
    data["features"].append(
        {"id": "late_fillet", "type": "fillet", "depends_on": ["base_pad"],
         "parameters": {"selector": {"kind": "parallel_to_axis", "axis": "Z"}, "radius": mm(2)}}
    )  # fmt: skip
    notes = {f.feature_id: f.notes for f in build_report(parse_cad_ir(data)).features}
    assert "previous solid feature 'mount_holes'" in notes["late_fillet"][0]


def test_primitive_alone_translates_and_mixed_with_sketches_does_not():
    data = fixture("mounting_plate")
    data["features"] = [
        {
            "id": "block",
            "type": "box",
            "parameters": {"length": mm(10), "width": mm(20), "height": mm(30)},
        }
    ]
    data["coordinate_systems"] = []
    report = translate_to_operations(parse_cad_ir(data))
    assert (
        report.operations[0].operation == "create_box"
        and report.features[0].status == "native"
    )
    data["features"].append(
        {
            "id": "cyl",
            "type": "cylinder",
            "parameters": {"radius": mm(2), "height": mm(3)},
        }
    )
    assert build_report(parse_cad_ir(data)).features[1].status == "unsupported"
    mixed = fixture("mounting_plate")
    mixed["features"].append(
        {
            "id": "block",
            "type": "box",
            "parameters": {"length": mm(1), "width": mm(1), "height": mm(1)},
        }
    )
    assert {f.feature_id: f.status for f in build_report(parse_cad_ir(mixed)).features}[
        "base_pad"
    ] == "unsupported"


def test_constraints_and_expectations_are_reported_as_ignored():
    data = fixture("mounting_plate")
    data["constraints"] = [
        {"id": "keep_symmetric", "type": "symmetric", "targets": ["mount_holes"]}
    ]
    data["validation_expectations"] = [
        {
            "id": "expect_height",
            "type": "bbox_z",
            "expected": 1,
            "unit": "cm",
            "tolerance": 0.001,
        }
    ]
    ir = parse_cad_ir(data)
    assert ir.validation_expectations[0].expected == pytest.approx(10)
    assert translate_to_operations(ir).ignored == [
        "constraint:keep_symmetric",
        "validation_expectation:expect_height",
    ]


def test_translation_does_not_mutate_the_ir():
    ir = parse_cad_ir(fixture("mounting_plate"))
    before = copy.deepcopy(ir.model_dump())
    translate_to_operations(ir)
    assert ir.model_dump() == before


# -------------------------------------------------------------- isolation
def test_importing_cad_ir_imports_no_cad_library_or_adapter():
    root = Path(__file__).resolve().parents[2]
    code = (
        f"import sys; sys.path.insert(0, {str(root)!r})\n"
        "import cad_ir, cad_ir.translators.to_operations\n"
        "bad = [m for m in sys.modules if m.split('.')[0] in {'FreeCAD','Part','PartDesign','Sketcher','cad_adapters','fastapi','sqlalchemy'}]\n"
        "assert not bad, bad\n"
        "assert not any(m.startswith('cad_engine.executor') or m == 'cad_engine.runtime' for m in sys.modules)\n"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
