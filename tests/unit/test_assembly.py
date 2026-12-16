"""Assembly intelligence without FreeCAD (F23, ADR D-034): schemas, CAD-IR 0.2, translator, DoF,
interference rule, risk, the mock adapter, capability gating and runtime/app rule equality."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from cad_adapters.base.models import AdapterConfig, DocumentRef, OperationRequest
from cad_adapters.freecad import FreeCADAdapter, build_capabilities
from cad_adapters.mock import MockAdapter
from cad_engine.runtime import freecad_runtime as rt
from cad_engine.schemas.assembly import (
    ASSEMBLY_OPERATIONS,
    JOINT_TYPES,
    normalize_assembly_params,
)
from cad_ir import CADIR, AssemblyIR, parse_cad_ir
from cad_ir.serialization.schema import (
    ASSEMBLY_SCHEMA_PATH,
    SCHEMA_PATH,
    render,
    render_assembly,
)
from cad_ir.translators.assembly import build_assembly_report, translate_assembly
from common.errors import CADError, ErrorCode
from common.results import ResultEnvelope
from engineering.assembly_engine import (
    INTERFERENCE_NOTE,
    assembly_plan_risk,
    assess_interference,
    compute_dof,
    is_interference,
    face_check,
    joint_checks,
    solver_check,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures"
TOP = {"kind": "planar_face", "normal": "+Z", "extreme": "max"}
BOTTOM = {"kind": "planar_face", "normal": "-Z", "extreme": "min"}
ZERO3 = {
    "x": {"value": 0, "unit": "mm"},
    "y": {"value": 0, "unit": "mm"},
    "z": {"value": 0, "unit": "mm"},
}
ZERO_ROT = {
    "x": {"value": 0, "unit": "deg"},
    "y": {"value": 0, "unit": "deg"},
    "z": {"value": 0, "unit": "deg"},
}


def two_part() -> dict:
    return json.loads((FIX / "assembly" / "two_part.json").read_text(encoding="utf-8"))


def code_of(call) -> ErrorCode:
    with pytest.raises(CADError) as info:
        call()
    return info.value.code


# ------------------------------------------------------------- schemas
def test_the_vocabulary_is_locked():
    """CONTRACTS C5 and C6 (1.10). Changing a name needs an ADR."""
    assert ASSEMBLY_OPERATIONS == (
        "create_assembly",
        "insert_component",
        "place_component",
        "add_joint",
        "inspect_assembly",
        "check_interference",
    )
    assert JOINT_TYPES == ("fixed", "revolute", "slider")


def test_a_joint_needs_both_face_selectors_and_two_different_components():
    ok = {
        "joint_id": "j1",
        "type": "fixed",
        "component_a": "a",
        "component_b": "b",
        "reference_a": TOP,
        "reference_b": BOTTOM,
    }
    assert normalize_assembly_params("add_joint", ok)["reference_a"] == TOP
    with pytest.raises(ValidationError):
        normalize_assembly_params("add_joint", {**ok, "component_b": "a"})
    for bad in (
        {**ok, "reference_a": {**TOP, "extreme": ""}},
        {**ok, "reference_a": {"kind": "planar_face", "normal": "+Z"}},
        {**ok, "reference_a": None},
        {**ok, "reference_a": {}},
        {**ok, "reference_a": "Face6"},
        {**ok, "type": "ball"},
    ):
        with pytest.raises(ValidationError):
            normalize_assembly_params("add_joint", bad)
    missing = {k: v for k, v in ok.items() if k != "reference_b"}
    with pytest.raises(ValidationError) as info:
        normalize_assembly_params("add_joint", missing)
    assert any(e["type"] == "missing" for e in info.value.errors())


def test_placement_is_never_defaulted():
    with pytest.raises(ValidationError):
        normalize_assembly_params(
            "place_component", {"component_id": "a", "position": ZERO3}
        )
    with pytest.raises(ValidationError):
        normalize_assembly_params(
            "place_component", {"component_id": "a", "rotation": ZERO_ROT}
        )
    out = normalize_assembly_params(
        "place_component",
        {"component_id": "a", "position": ZERO3, "rotation": ZERO_ROT},
    )
    assert out["position"] == {"x": 0.0, "y": 0.0, "z": 0.0}
    with pytest.raises(CADError):  # a length without a unit is an error, not a default
        normalize_assembly_params(
            "place_component",
            {
                "component_id": "a",
                "position": {"x": 1, "y": 0, "z": 0},
                "rotation": ZERO_ROT,
            },
        )


def test_unknown_fields_and_operations_are_refused():
    with pytest.raises(ValidationError):
        normalize_assembly_params(
            "insert_component",
            {"component_id": "a", "source_document": "p", "face": "Face6"},
        )
    with pytest.raises(ValidationError):
        normalize_assembly_params(
            "insert_component", {"component_id": "a", "source_document": "../p"}
        )
    with pytest.raises(KeyError):
        normalize_assembly_params("explode_view", {})


# ------------------------------------------------------------ CAD-IR 0.2
def test_the_two_part_ir_loads_and_round_trips():
    ir = parse_cad_ir(two_part())
    assert isinstance(ir, AssemblyIR) and ir.blockers() == {}
    again = parse_cad_ir(json.loads(json.dumps(ir.model_dump(mode="json"))))
    assert again == ir


def test_part_documents_still_load_as_0_1():
    data = json.loads(
        (FIX / "cad_ir" / "mounting_plate.json").read_text(encoding="utf-8")
    )
    assert isinstance(parse_cad_ir(data), CADIR)


def test_both_committed_schemas_are_current():
    assert SCHEMA_PATH.read_text(encoding="utf-8") == render()
    assert ASSEMBLY_SCHEMA_PATH.read_text(encoding="utf-8") == render_assembly()
    assert (
        json.loads(render_assembly())["properties"]["schema_version"]["const"] == "0.2"
    )


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: d["components"].append(dict(d["components"][0])),  # duplicate id
        lambda d: d["joints"][0].update(component_b="ghost"),  # dangling endpoint
        lambda d: d["joints"][0].update(component_b="block_a"),  # joint to itself
        lambda d: d["joints"][0].update(type="ball"),  # outside the joint vocabulary
        lambda d: d["document"].update(document_type="part"),
        lambda d: d.update(assembly={}),  # unknown block
        lambda d: d["components"][0].update(
            face="Face6"
        ),  # CAD names do not exist in the IR
        lambda d: d.update(components=[]),
    ],
)
def test_invalid_assembly_ir_is_cad_ir_invalid(edit):
    data = two_part()
    edit(data)
    assert code_of(lambda: parse_cad_ir(data)) == ErrorCode.CAD_IR_INVALID


def test_a_part_ir_cannot_carry_an_assembly_block():
    data = json.loads(
        (FIX / "cad_ir" / "mounting_plate.json").read_text(encoding="utf-8")
    )
    data["components"] = two_part()["components"]
    assert code_of(lambda: parse_cad_ir(data)) == ErrorCode.CAD_IR_INVALID


# ---------------------------------------------------------- translator
def test_golden_two_part_assembly_translates_to_the_expected_operations():
    ops = [
        o.model_dump() for o in translate_assembly(parse_cad_ir(two_part())).operations
    ]
    expected = json.loads(
        (FIX / "assembly" / "two_part.operations.json").read_text(encoding="utf-8")
    )
    assert ops == expected
    for o in ops:  # every planned operation passes its own schema
        normalize_assembly_params(o["operation"], o["params"])
    assert [o["operation"] for o in ops] == [
        "create_assembly",
        "insert_component",
        "insert_component",
        "place_component",
        "add_joint",
    ]


def test_missing_joint_values_trigger_clarification_not_a_guess():
    data = two_part()
    data["joints"][0]["reference_b"] = None
    ir = parse_cad_ir(data)
    assert ir.joints[0].blocked_by == ["field:reference_b"]
    with pytest.raises(CADError) as info:
        translate_assembly(ir)
    assert info.value.code == ErrorCode.CLARIFICATION_REQUIRED
    assert info.value.details["missing"] == {"j1": ["field:reference_b"]}
    assert build_assembly_report(ir).ok is False


def test_a_grounded_component_without_a_pose_is_blocked_and_no_pose_is_invented():
    data = two_part()
    data["components"][0]["placement"] = {"position_mm": None, "rotation_deg": None}
    ir = parse_cad_ir(data)
    assert ir.blockers() == {"block_a": ["field:placement"]}
    assert code_of(lambda: translate_assembly(ir)) == ErrorCode.CLARIFICATION_REQUIRED
    # half a pose is blocked too
    data["components"][0]["placement"] = {
        "position_mm": [0, 0, 0],
        "rotation_deg": None,
    }
    assert parse_cad_ir(data).blockers() == {"block_a": ["field:placement"]}
    # a free component with no pose is fine, and no place_component is made for it
    ops = translate_assembly(parse_cad_ir(two_part())).operations
    assert not [
        o for o in ops if o.operation == "place_component" and o.feature_id == "block_b"
    ]


def test_suppressed_items_are_left_out_and_said_so():
    data = two_part()
    data["components"][1]["suppressed"] = True
    report = translate_assembly(parse_cad_ir(data))
    assert [o.operation for o in report.operations] == [
        "create_assembly",
        "insert_component",
        "place_component",
    ]
    assert any("suppressed" in n and "j1" in n for n in report.notes)
    data = two_part()
    data["joints"][0]["suppressed"] = True
    assert any("j1" in n for n in translate_assembly(parse_cad_ir(data)).notes)


def test_an_assembly_with_no_grounded_component_says_poses_are_relative():
    data = two_part()
    data["components"][0].update(grounded=False)
    assert any(
        "no component is grounded" in n
        for n in translate_assembly(parse_cad_ir(data)).notes
    )


# ----------------------------------------------------------------- DoF
def comps(*grounded_flags):
    return [{"id": f"c{i}", "grounded": g} for i, g in enumerate(grounded_flags)]


def joint(jid, kind, a, b, **kw):
    return {"id": jid, "type": kind, "component_a": a, "component_b": b, **kw}


@pytest.mark.parametrize(
    ("kind", "total", "status"),
    [
        ("fixed", 0, "fully_constrained"),
        ("revolute", 1, "under_constrained"),
        ("slider", 1, "under_constrained"),
    ],
)
def test_dof_by_joint_type_is_always_labeled_computed(kind, total, status):
    dof = compute_dof(comps(True, False), [joint("j", kind, "c0", "c1")])
    assert (
        dof["method"] == "computed"
        and dof["total"] == total
        and dof["status"] == status
    )
    assert "not a solver result" in dof["assumption"]


def test_dof_floating_redundant_and_over_constrained_cases():
    assert (
        compute_dof(comps(True, False), [])["floating"] == ["c1"]
        and compute_dof(comps(True, False), [])["total"] == 6
    )
    both = compute_dof(comps(True, True), [joint("j", "fixed", "c0", "c1")])
    assert both["redundant_rows"] == 6 and both["status"] == "over_constrained"
    twice = compute_dof(
        comps(True, False),
        [joint("j1", "fixed", "c0", "c1"), joint("j2", "fixed", "c0", "c1")],
    )
    assert (
        twice["raw"] == -6
        and twice["total"] == 0
        and twice["status"] == "over_constrained"
    )
    chain = compute_dof(
        comps(True, False, False),
        [joint("j1", "revolute", "c0", "c1"), joint("j2", "revolute", "c1", "c2")],
    )
    assert chain["total"] == 2 and chain["floating"] == []
    skipped = compute_dof(
        comps(True, False), [joint("j", "fixed", "c0", "c1", suppressed=True)]
    )
    assert skipped["total"] == 6


# ------------------------------------------------- verdict rules, risk
def test_interference_rule_has_a_floor_and_a_relative_tolerance():
    assert is_interference(500, 2000, 1000, 1e-4, 1.0)
    assert not is_interference(
        0.0, 2000, 1000, 1e-4, 1.0
    )  # touching faces: zero common volume
    assert not is_interference(0.5, 2000, 1000, 1e-4, 1.0)  # below the floor
    assert not is_interference(
        2.0, 2e6, 2e6, 1e-3, 1.0
    )  # below the relative tolerance (2000 mm3)


def test_the_interference_report_is_labeled_and_lists_what_it_did_not_check():
    raw = {
        "pairs": [
            {
                "a": "a",
                "b": "b",
                "common_volume_mm3": 0.0,
                "volume_a_mm3": 8,
                "volume_b_mm3": 8,
            }
        ],
        "not_checked": [{"id": "c", "reason": "the component has no solid"}],
        "checked_pairs": 1,
    }
    out = assess_interference(raw, 1e-4)
    assert out["geometric_check"] is True and out["note"] == INTERFERENCE_NOTE
    assert (
        out["interference_found"] is False
        and out["clear_pairs"] == 1
        and out["not_checked"][0]["id"] == "c"
    )
    for word in ("safe", "acceptable", "compliant", "passes"):
        assert word not in out["note"].lower()


def test_assembly_plan_risk_table():
    assert assembly_plan_risk(["inspect_assembly"]) == "read"
    assert assembly_plan_risk(["check_interference", "inspect_assembly"]) == "read"
    assert (
        assembly_plan_risk(
            ["create_assembly", "insert_component", "place_component", "add_joint"]
        )
        == "low"
    )
    assert assembly_plan_risk(["add_joint"]) == "high"
    assert assembly_plan_risk(["insert_component", "place_component"]) == "high"
    assert assembly_plan_risk(["place_component", "check_interference"]) == "high"


# -------------------------------------------- solver and joint reports
def test_a_non_zero_solver_code_is_an_explicit_failed_check():
    assert solver_check(0)["status"] == "pass"
    failed = solver_check(-3)
    assert (
        failed["status"] == "fail"
        and "failure or conflict (code -3)" in failed["message"]
        and failed["measured"] == -3
    )
    assert (
        solver_check(None)["status"] == "fail"
        and "not solved" in solver_check(None)["message"]
    )


def test_an_unsatisfied_joint_is_reported_even_when_the_solver_said_zero():
    checks = {c["id"]: c for c in joint_checks("j2", "fixed", 10.0, 1.0)}
    assert (
        checks["joint_satisfied_j2"]["status"] == "fail"
        and "10.000 mm apart" in checks["joint_satisfied_j2"]["message"]
    )
    assert all(c["status"] == "pass" for c in joint_checks("j1", "fixed", 0.0, -1.0))
    assert [c["id"] for c in joint_checks("s", "slider", 7.0, 1.0)] == [
        "joint_axes_s"
    ]  # a slider may slide
    assert (
        joint_checks("r", "revolute", 0.0, 0.5)[-1]["status"] == "fail"
    )  # axes must stay parallel


def test_the_runtime_and_the_app_apply_the_same_rules():
    for kind, gap, dot in [
        ("fixed", 0, 1),
        ("fixed", 10, 1),
        ("revolute", 0.005, -1),
        ("slider", 50, 1),
        ("fixed", 0, 0.3),
    ]:
        assert rt._joint_checks("j", kind, gap, dot, 0.01) == joint_checks(
            "j", kind, gap, dot, 0.01
        )
    for code in (0, 1, -2, None):
        assert rt._solver_check(code) == solver_check(code)


def test_a_blank_joint_reference_slot_is_refused_by_the_runtime_guard():
    thing = object()
    assert rt._reference_ok([thing, ["Face6", "Face6"]])
    for bad in (
        [thing, ["Face6", ""]],
        [thing, ["", "Face6"]],
        [thing, ["Face6"]],
        [None, ["Face6", "Face6"]],
        [thing, [" ", "Face6"]],
        None,
        [],
    ):
        assert not rt._reference_ok(bad)


# -------------------------------------------------------- mock adapter
def mock_with_parts() -> MockAdapter:
    m = MockAdapter()
    assert m.connect(AdapterConfig(workspace_root="memory")).ok
    for name, size in (("pa", (20, 20, 10)), ("pb", (10, 10, 10))):
        m.documents[name] = {"operations": ["create_box"]}
        m.inspections[name] = {
            "body": {"bounding_box_mm": {"min": [0, 0, 0], "max": list(size)}}
        }
    return m


def run(m: MockAdapter, operation, params, source=None, target=None) -> ResultEnvelope:
    return m.execute_operation(
        OperationRequest(
            operation=operation,
            params=params,
            target_name=target,
            source=DocumentRef(name=source) if source else None,
        )
    )


def build_on_mock(m: MockAdapter, joint_type="fixed") -> str:
    doc = "asm_0"
    assert run(m, "create_assembly", {}, None, doc).ok
    for n, op in enumerate(
        translate_assembly(parse_cad_ir(two_part())).operations[1:], start=1
    ):
        params = dict(op.params)
        if op.operation == "add_joint":
            params["type"] = joint_type
        target = f"asm_{n}"
        result = run(m, op.operation, params, doc, target)
        assert result.ok, (op.operation, result.error)
        doc = target
    return doc


def test_the_golden_scenario_on_the_mock_matches_the_hand_numbers():
    m = mock_with_parts()
    doc = build_on_mock(m)
    model = run(m, "inspect_assembly", {}, doc).data
    b = next(c for c in model["components"] if c["id"] == "block_b")
    assert b["position_mm"] == [5.0, 5.0, 10.0] and b["bounding_box_mm"]["max"] == [
        15.0,
        15.0,
        20.0,
    ]
    assert (
        model["degrees_of_freedom"]["total"] == 0
        and model["degrees_of_freedom"]["method"] == "computed"
    )
    assert model["validation"]["status"] == "pass" and model["simulated"] is True
    rev = mock_with_parts()
    assert (
        run(rev, "inspect_assembly", {}, build_on_mock(rev, "revolute")).data[
            "degrees_of_freedom"
        ]["total"]
        == 1
    )


def test_a_non_zero_solver_code_is_reported_explicitly_on_the_mock():
    m = mock_with_parts()
    doc = build_on_mock(m)
    m.solver_code = 4
    model = run(m, "inspect_assembly", {}, doc).data
    assert model["solver"] == {"code": 4, "ok": False}
    check = next(c for c in model["validation"]["checks"] if c["id"] == "solver_ok")
    assert check["status"] == "fail" and "code 4" in check["message"]
    assert model["validation"]["status"] == "fail"
    # building on a failing solver is refused with the report attached
    result = run(
        m,
        "add_joint",
        {
            "joint_id": "j2",
            "type": "fixed",
            "component_a": "block_a",
            "component_b": "block_b",
            "reference_a": TOP,
            "reference_b": BOTTOM,
        },
        doc,
        "asm_x",
    )
    assert not result.ok and result.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    assert "asm_x" not in m.documents


def test_two_fixed_joints_on_one_component_are_flagged_not_just_counted():
    m = mock_with_parts()
    doc = build_on_mock(m)
    # a second fixed joint that cannot hold: A's bottom to B's top
    conflict = run(
        m,
        "add_joint",
        {
            "joint_id": "j2",
            "type": "fixed",
            "component_a": "block_a",
            "component_b": "block_b",
            "reference_a": BOTTOM,
            "reference_b": TOP,
        },
        doc,
        "asm_c",
    )
    assert (
        not conflict.ok and conflict.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    )
    failed = [
        c
        for c in conflict.error.details["validation"]["checks"]
        if c["status"] == "fail"
    ]
    assert failed and all(
        "not satisfied" in c["message"]
        for c in failed
        if c["id"].startswith("joint_satisfied")
    )
    assert any(c["id"].startswith("joint_faces_") for c in failed)
    # a repeated identical joint holds, but the count says over-constrained
    again = run(
        m,
        "add_joint",
        {
            "joint_id": "j2",
            "type": "fixed",
            "component_a": "block_a",
            "component_b": "block_b",
            "reference_a": TOP,
            "reference_b": BOTTOM,
        },
        doc,
        "asm_d",
    )
    assert again.ok
    dof = run(m, "inspect_assembly", {}, "asm_d").data["degrees_of_freedom"]
    assert (
        dof["status"] == "over_constrained"
        and dof["raw"] == -6
        and dof["method"] == "computed"
    )


def test_mock_interference_finds_overlap_and_ignores_separation_and_touching():
    def verdict(pos):
        m = mock_with_parts()
        doc = "asm_0"
        run(m, "create_assembly", {}, None, doc)
        for i, (cid, src, grounded) in enumerate(
            [("block_a", "pa", True), ("block_b", "pb", False)], start=1
        ):
            run(
                m,
                "insert_component",
                {"component_id": cid, "source_document": src, "grounded": grounded},
                doc,
                f"i{i}",
            )
            doc = f"i{i}"
        for i, (cid, p) in enumerate(
            [("block_a", (0, 0, 0)), ("block_b", pos)], start=1
        ):
            position = {
                k: {"value": v, "unit": "mm"} for k, v in zip("xyz", p, strict=True)
            }
            assert run(
                m,
                "place_component",
                {"component_id": cid, "position": position, "rotation": ZERO_ROT},
                doc,
                f"p{i}",
            ).ok
            doc = f"p{i}"
        return run(m, "check_interference", {}, doc).data

    hit = verdict((10, 10, 5))
    assert hit["interference_found"] and hit["pairs"][0][
        "common_volume_mm3"
    ] == pytest.approx(500)
    assert hit["geometric_check"] is True and "Not a clearance" in hit["note"]
    assert not verdict((100, 0, 0))["interference_found"]
    touching = verdict((0, 0, 10))
    assert not touching["interference_found"] and touching["pairs"] == []


def test_a_component_without_a_solid_is_listed_as_not_checked():
    m = mock_with_parts()
    m.documents["pe"] = {
        "operations": ["import"]
    }  # no scripted bounding box: nothing to measure
    run(m, "create_assembly", {}, None, "a0")
    run(
        m,
        "insert_component",
        {"component_id": "ghost", "source_document": "pe"},
        "a0",
        "a1",
    )
    data = run(m, "check_interference", {}, "a1").data
    assert data["not_checked"] == [
        {"id": "ghost", "reason": "the component has no solid"}
    ]


def test_mock_refuses_bad_requests_like_the_real_adapter():
    m = mock_with_parts()
    doc = build_on_mock(m)
    assert (
        run(
            m,
            "place_component",
            {"component_id": "block_b", "position": ZERO3, "rotation": ZERO_ROT},
            doc,
            "z",
        ).error.code
        == ErrorCode.INVALID_OPERATION
    )
    assert (
        run(
            m,
            "insert_component",
            {"component_id": "block_b", "source_document": "pb"},
            doc,
            "z2",
        ).error.code
        == ErrorCode.INVALID_OPERATION
    )
    assert (
        run(
            m,
            "insert_component",
            {"component_id": "n", "source_document": "nothing"},
            doc,
            "z3",
        ).error.code
        == ErrorCode.DOCUMENT_NOT_FOUND
    )
    assert (
        run(m, "inspect_assembly", {}).error.code
        == ErrorCode.MISSING_REQUIRED_PARAMETER
    )
    assert (
        run(m, "inspect_assembly", {}, "pa").error.code == ErrorCode.DOCUMENT_NOT_FOUND
    )
    assert (
        run(m, "add_joint", {"joint_id": "x"}, doc, "z4").error.code
        == ErrorCode.MISSING_REQUIRED_PARAMETER
    )
    assert run(m, "create_assembly", {}, None, doc).error.code == ErrorCode.CONFLICT


# ----------------------------------------------------- capability gating
NO_ASSEMBLY = {
    "part": True,
    "sketcher": True,
    "partdesign": True,
    "techdraw": False,
    "assembly": False,
}
WITH_ASSEMBLY = {**NO_ASSEMBLY, "assembly": True}


def connected(modules) -> FreeCADAdapter:
    adapter = FreeCADAdapter(
        probe=lambda: ResultEnvelope.ok_result(
            {"freecad_version": "9.9.9", "modules": modules}
        )
    )
    adapter._executor = object()  # type: ignore[assignment]  # proves nothing is launched
    assert adapter.connect(AdapterConfig(workspace_root="unused")).ok
    return adapter


def test_without_the_assembly_workbench_every_assembly_operation_is_unsupported_and_nothing_starts():
    adapter = connected(NO_ASSEMBLY)
    report = adapter.get_capabilities().data
    assert (
        report.features["assembly"] is False
        and report.features["assembly_joints"] == []
    )
    for name in ASSEMBLY_OPERATIONS:
        assert (
            report.operations[name] == "unsupported"
            and "Assembly workbench" in report.reasons[name]
        )
        result = adapter.execute_operation(OperationRequest(operation=name, params={}))
        assert not result.ok and result.error.code == ErrorCode.CAPABILITY_UNSUPPORTED


def test_with_the_workbench_the_operations_and_joint_types_are_reported_from_the_probe():
    report = build_capabilities({"freecad_version": "1.1.4", "modules": WITH_ASSEMBLY})
    assert all(report.operations[n] == "native" for n in ASSEMBLY_OPERATIONS)
    assert report.features["assembly_joints"] == ["fixed", "revolute", "slider"]
    no_part = build_capabilities({"modules": {**WITH_ASSEMBLY, "part": False}})
    assert all(no_part.operations[n] == "unsupported" for n in ASSEMBLY_OPERATIONS)


def test_assembly_operations_never_enter_the_body_operation_list():
    from cad_engine.executor.primitives import MODELING_OPERATIONS, SUPPORTED_OPERATIONS

    assert not set(ASSEMBLY_OPERATIONS) & set(MODELING_OPERATIONS)
    assert set(ASSEMBLY_OPERATIONS) <= set(SUPPORTED_OPERATIONS)


# ---- F32: joints are checked against the faces that were asked for --------------------------

Z_UP, Z_DOWN = (0.0, 0.0, 1.0), (0.0, 0.0, -1.0)
SEAT = (10.0, 10.0, 10.0)


def faces(kind, centre_b, normal_b=Z_DOWN, centre_a=SEAT, normal_a=Z_UP):
    return face_check("j1", kind, centre_a, normal_a, centre_b, normal_b)


@pytest.mark.parametrize("kind", ["fixed", "revolute", "slider"])
def test_mated_faces_pass(kind):
    check = faces(kind, SEAT)
    assert check["id"] == "joint_faces_j1" and check["status"] == "pass"


@pytest.mark.parametrize("kind", ["fixed", "revolute", "slider"])
def test_an_unmoved_block_fails_whatever_the_stored_frames_say(kind):
    # The 1.0.0 defect: block B's bottom face is still at (5, 5, 0), inside block A.
    check = faces(kind, (5.0, 5.0, 0.0))
    assert check["status"] == "fail" and "j1" in check["message"]


def test_only_a_slider_may_be_apart_along_the_normal():
    apart = (10.0, 10.0, 17.0)
    assert faces("slider", apart)["status"] == "pass"
    assert faces("fixed", apart)["status"] == "fail"
    assert faces("revolute", apart)["measured"] == 7.0


@pytest.mark.parametrize("normal_b", [Z_UP, (1.0, 0.0, 0.0)])
def test_faces_that_do_not_point_at_each_other_fail(normal_b):
    assert faces("fixed", SEAT, normal_b=normal_b)["status"] == "fail"


def test_the_gap_tolerance_edge():
    assert faces("fixed", (10.0, 10.0, 10.009))["status"] == "pass"
    assert faces("fixed", (10.0, 10.0, 10.011))["status"] == "fail"


@pytest.mark.parametrize(
    "centre_b", [None, (float("nan"), 0.0, 0.0), (float("inf"), 0, 0)]
)
def test_a_face_that_cannot_be_measured_fails_closed(centre_b):
    check = faces("fixed", centre_b)
    assert check["status"] == "fail" and check["measured"] is None


def test_runtime_and_app_hold_the_same_face_rule():
    for kind in ("fixed", "revolute", "slider"):
        for centre in (SEAT, (5.0, 5.0, 0.0), (10.0, 10.0, 17.0), None):
            assert rt._joint_face_check(
                "j", kind, SEAT, Z_UP, centre, Z_DOWN, 0.01
            ) == face_check("j", kind, SEAT, Z_UP, centre, Z_DOWN, 0.01)


class _Obj:
    def __init__(self, name, type_id="App::Link", objects=None):
        self.Name, self.TypeId = name, type_id
        self.Document = type("Doc", (), {"getObject": lambda _, n: objects[n]})()


@pytest.mark.parametrize(
    ("version", "rooted"),
    [(["1", "0", "0"], True), (["1", "1", "4"], False), (["x"], False)],
)
def test_the_joint_reference_form_follows_the_freecad_version(version, rooted):
    link = _Obj("block_b")
    asm = _Obj("Assembly", "Assembly::AssemblyObject", {"block_b": link})
    app = type("App", (), {"Version": staticmethod(lambda: version)})

    ref = rt._joint_reference(app, asm, link, "Face5")

    if rooted:
        assert ref == [asm, ["block_b.Face5", "block_b.Face5"]]
    else:
        assert ref == [link, ["Face5", "Face5"]]
    assert rt._reference_link(ref) is link
