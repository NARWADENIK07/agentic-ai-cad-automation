"""F10 pure code: IR builder, plan, policy, recovery, measurement. No adapter, no model."""

from __future__ import annotations

import pytest

from agent_core.execution.measure import check_expectations, measurements_from
from agent_core.planning import build_cad_ir, build_plan, plan_hash
from agent_core.planning.plan import PlanExpectation
from agent_core.policy import decide_policy
from agent_core.recovery import RecoveryPolicy, classify_failure, decide_recovery
from agent_core.requirements import Requirement
from cad_ir.translators.to_operations import translate_to_operations
from common.errors import CADError, ErrorCode


def R(field, value, kind="length"):
    return Requirement(
        field=field,
        kind=kind,
        value=value,
        unit="mm" if kind == "length" else None,
        provenance="user",
        source="request",
        span="x",
    )


def plate(**over):
    base = {
        "plate_length": R("plate_length", 120),
        "plate_width": R("plate_width", 80),
        "plate_thickness": R("plate_thickness", 10),
        "hole_diameter": R("hole_diameter", 8),
        "hole_count": R("hole_count", 4, "count"),
        "hole_reference": R("hole_reference", "plate_edges", "enum"),
        "hole_edge_offset": R("hole_edge_offset", 10),
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def plan_of(reqs, intent="create_mounting_plate"):
    ir = build_cad_ir(intent, reqs)
    return ir, build_plan(
        ir,
        translate_to_operations(ir),
        request_id="req_t",
        intent=intent,
        document_name="d",
    )


# ------------------------------------------------------------- IR builder
def test_edge_offset_gives_four_corner_holes_marked_user_sourced():
    ir, plan = plan_of(plate())
    holes = next(f for f in ir.features if f.type == "hole_pattern").parameters[
        "positions"
    ]
    assert [(p["x"]["value"], p["y"]["value"]) for p in holes] == [
        (10, 10),
        (110, 10),
        (10, 70),
        (110, 70),
    ]
    assert {p.id: p.source for p in ir.parameters}[
        "plate_length"
    ] == "user" and ir.approval_blockers() == []
    assert plan.assumptions == []


def test_separate_x_and_y_offsets_are_honoured():
    reqs = plate(
        hole_edge_offset=None,
        hole_offset_x=R("hole_offset_x", 15),
        hole_offset_y=R("hole_offset_y", 12),
    )
    holes = next(
        f
        for f in build_cad_ir("create_mounting_plate", reqs).features
        if f.type == "hole_pattern"
    )
    assert [(p["x"]["value"], p["y"]["value"]) for p in holes.parameters["positions"]][
        0
    ] == (15, 12)


def test_center_reference_shifts_explicit_positions():
    reqs = plate(
        hole_edge_offset=None,
        hole_reference=R("hole_reference", "plate_center", "enum"),
        hole_count=R("hole_count", 1, "count"),
        hole_positions=R("hole_positions", [[0.0, 0.0]], "positions"),
    )
    holes = next(
        f
        for f in build_cad_ir("create_mounting_plate", reqs).features
        if f.type == "hole_pattern"
    )
    assert [
        (p["x"]["value"], p["y"]["value"]) for p in holes.parameters["positions"]
    ] == [(60, 40)]


@pytest.mark.parametrize(
    "reqs,why",
    [
        (plate(hole_count=R("hole_count", 6, "count")), "four corners"),
        (
            plate(hole_reference=R("hole_reference", "plate_center", "enum")),
            "plate center",
        ),
        (
            plate(hole_edge_offset=R("hole_edge_offset", 3)),
            "does not fit",
        ),  # radius 4 > offset 3
        (plate(hole_edge_offset=R("hole_edge_offset", 61)), "overlap"),
    ],
)
def test_layouts_that_need_a_guess_or_do_not_fit_are_refused(reqs, why):
    with pytest.raises(CADError) as err:
        build_cad_ir("create_mounting_plate", reqs)
    assert err.value.code is ErrorCode.INVALID_PARAMETERS and why in err.value.message


def test_a_missing_required_value_is_never_defaulted():
    with pytest.raises(CADError) as err:
        build_cad_ir("create_mounting_plate", plate(hole_diameter=None))
    assert err.value.code is ErrorCode.CLARIFICATION_REQUIRED


def test_unsupported_intent_is_rejected():
    with pytest.raises(CADError) as err:
        build_cad_ir("modify_parameter", {})
    assert err.value.code is ErrorCode.CAPABILITY_UNSUPPORTED


def test_cylinder_radius_is_derived_and_labelled_so():
    ir, plan = plan_of(
        {"diameter": R("diameter", 20), "height": R("height", 15)}, "create_cylinder"
    )
    assert {p.id: p.source for p in ir.parameters}["cyl_radius"] == "derived"
    assert (
        plan.steps[0].operation == "create_cylinder"
        and "diameter 20 mm" in plan.steps[0].description
    )
    assert any("Derived" in x for x in plan.limitations)


# -------------------------------------------------------- plan and hash
def test_plan_hash_changes_with_any_change():
    _, plan = plan_of(plate())
    changed = plan.model_copy(deep=True)
    changed.steps[1].params["length"]["value"] = 11
    assert plan_hash(plan) == plan_hash(plan.model_dump(mode="json")) and plan_hash(
        plan
    ) != plan_hash(changed)


def test_plan_text_lists_expected_outputs_and_the_hole_centres():
    _, plan = plan_of(plate())
    assert "(10, 10), (110, 10), (10, 70), (110, 70)" in plan.steps[2].description
    assert any("120 × 80 × 10" in x for x in plan.expected_outputs)


# ----------------------------------------------------------------- policy
def test_policy_follows_c12():
    _, plan = plan_of(plate())
    assert decide_policy(plan).approval_required
    assert not decide_policy(plan, auto_run_low_risk=True).approval_required
    assert decide_policy(
        plan.model_copy(update={"risk": "modify"}), auto_run_low_risk=True
    ).approval_required
    high = decide_policy(
        plan.model_copy(update={"risk": "high"}), auto_run_low_risk=True
    )
    assert high.approval_required and high.explicit_confirmation
    assumed = plan.model_copy(
        update={"assumptions": ["Plate thickness is an assumed default."]}
    )
    decision = decide_policy(assumed, auto_run_low_risk=True)
    assert decision.approval_required and any(
        "Assumption" in r for r in decision.reasons
    )
    assert not decide_policy(plan.model_copy(update={"risk": "read"})).approval_required


# --------------------------------------------------------------- recovery
@pytest.mark.parametrize(
    "code,expected",
    [
        ("EXECUTION_TIMEOUT", "transient"),
        ("SESSION_UNAVAILABLE", "transient"),
        ("INVALID_PARAMETERS", "needs_user_input"),
        ("MISSING_REQUIRED_PARAMETER", "needs_user_input"),
        ("GEOMETRY_VALIDATION_FAILED", "permanent"),
        ("CAD_NOT_INSTALLED", "permanent"),
    ],
)
def test_failure_classes(code, expected):
    assert classify_failure({"code": code, "retryable": False}) == expected


def test_a_retryable_flag_cannot_make_bad_values_retry():
    assert (
        classify_failure({"code": "INVALID_PARAMETERS", "retryable": True})
        == "needs_user_input"
    )
    assert (
        decide_recovery(
            {"code": "INVALID_PARAMETERS", "retryable": True},
            step_attempts=1,
            total_retries=0,
        ).retry
        is False
    )


def test_retry_bounds():
    timeout = {"code": "EXECUTION_TIMEOUT", "retryable": True}
    assert decide_recovery(timeout, step_attempts=1, total_retries=0).retry
    assert decide_recovery(timeout, step_attempts=2, total_retries=1).retry
    assert not decide_recovery(
        timeout, step_attempts=3, total_retries=2
    ).retry  # per-step limit (2 retries)
    assert not decide_recovery(
        timeout, step_attempts=1, total_retries=3
    ).retry  # total limit
    assert not decide_recovery(
        timeout, step_attempts=1, total_retries=0, policy=RecoveryPolicy(0, 0)
    ).retry


# ------------------------------------------------------------ measurement
def _inspection(size=(120, 80, 10), holes=None, solids=1):
    holes = [
        {"diameter_mm": 8.0, "center_mm": [x, y, 0.0]}
        for x, y in (
            holes if holes is not None else [(10, 10), (110, 10), (10, 70), (110, 70)]
        )
    ]
    return {
        "body": {
            "solid_count": solids,
            "bounding_box_mm": {"size": list(size)},
            "holes": holes,
        }
    }


def _expectations():
    ir, _ = plan_of(plate())
    return _plan_expectations(ir)


def _plan_expectations(ir):
    return [
        PlanExpectation(
            id=e.id,
            type=e.type,
            expected=e.expected,
            unit=e.unit,
            tolerance=e.tolerance,
            feature_id=e.feature_id,
            index=getattr(e, "x_index", None),
        )
        for e in ir.validation_expectations
    ]


def test_measured_values_that_match_pass():
    report = check_expectations(_expectations(), measurements_from(_inspection()))
    assert report["status"] == "pass" and all(
        c["status"] == "pass" for c in report["checks"]
    )


def test_each_kind_of_mismatch_fails():
    exp = _expectations()
    assert (
        check_expectations(exp, measurements_from(_inspection(size=(120, 80, 10.5))))[
            "status"
        ]
        == "fail"
    )
    assert (
        check_expectations(exp, measurements_from(_inspection(solids=2)))["status"]
        == "fail"
    )
    assert (
        check_expectations(
            exp, measurements_from(_inspection(holes=[(10, 10), (110, 10), (10, 70)]))
        )["status"]
        == "fail"
    )
    moved = check_expectations(
        exp,
        measurements_from(
            _inspection(holes=[(10, 10), (110, 10), (10, 70), (110, 71)])
        ),
    )
    assert (
        moved["status"] == "fail"
        and next(c for c in moved["checks"] if c["id"] == "hole_4_center")["status"]
        == "fail"
    )


def test_wrong_diameter_fails():
    data = _inspection()
    data["body"]["holes"][0]["diameter_mm"] = 8.5
    assert (
        check_expectations(_expectations(), measurements_from(data))["status"] == "fail"
    )


def test_nothing_measured_is_a_warning_never_a_pass():
    report = check_expectations(_expectations(), measurements_from(None))
    assert report["status"] == "warn" and {c["status"] for c in report["checks"]} == {
        "unmeasured"
    }
