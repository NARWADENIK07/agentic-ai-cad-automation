"""F26 step 3: rule pack format, closed vocabulary and deterministic evaluation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from agent_core.execution.measure import measurements_from
from common.errors import CADError, ErrorCode
from engineering.rule_packs import (
    MAX_PACK_BYTES,
    RuleContext,
    evaluate_packs,
    parse_pack,
)

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "rule_packs" / "test_values.yaml"
)
PLATE = RuleContext(intent="create_mounting_plate", outline="rectangular")


def pack(**overrides: Any):
    return parse_pack(
        FIXTURE.read_text(encoding="utf-8")
        if not overrides
        else yaml.safe_dump(overrides)
    )


def inspection(
    holes: list[tuple[float, float, float]], size=(120.0, 80.0, 10.0), axes=True
) -> dict[str, Any]:
    return {
        "body": {
            "bounding_box_mm": {
                "min": [0, 0, 0],
                "max": list(size),
                "size": list(size),
            },
            "solid_count": 1,
            "holes": [
                {
                    "diameter_mm": d,
                    "center_mm": [x, y, 0.0],
                    **({"axis": [0, 0, 1]} if axes else {}),
                }
                for x, y, d in holes
            ],
        }
    }


def run(holes, ctx=PLATE, **kw):
    return evaluate_packs([pack()], measurements_from(inspection(holes, **kw)), ctx)


def by_rule(report: dict[str, Any], rule: str) -> list[dict[str, Any]]:
    return [c for c in report["checks"] if c["rule_id"] == rule]


def test_a_violation_names_the_rule_and_the_measured_value() -> None:
    # hole 1: center 5 mm from the left edge, diameter 8 -> edge distance 1 mm; the minimum is 1.5 x 8 = 12 mm
    report = run([(5, 40, 8), (60, 40, 8)])
    bad = by_rule(report, "hole_edge_distance")[0]
    assert (
        bad["status"] == "warn"
        and bad["id"] == "rule_test_plate_rules_hole_edge_distance_1"
    )
    assert bad["measured"] == pytest.approx(1.0) and bad["expected"] == pytest.approx(
        12.0
    )
    assert (
        bad["pack_id"] == "test_plate_rules"
        and bad["pack_version"] == 1
        and bad["configured"] is True
    )
    assert bad["citation"] == {"document": "Test document", "locator": "section 1"}
    assert (
        "rule hole_edge_distance" in bad["message"]
        and "configured check" in bad["message"]
    )
    assert "1.000 mm" in bad["message"] and "12.000 mm" in bad["message"]
    assert report["status"] == "warn" and "Not a compliance result" in report["note"]
    assert report["packs"] == [{"id": "test_plate_rules", "version": 1}]


def test_a_severity_fail_rule_makes_the_report_fail() -> None:
    report = run(
        [(30, 40, 8), (34, 40, 8)]
    )  # 4 mm center spacing -> edge gap -4 mm, minimum 5
    spacing = by_rule(report, "hole_spacing")[0]
    assert (
        spacing["status"] == "fail"
        and spacing["holes"] == [1, 2]
        and spacing["measured"] == pytest.approx(-4.0)
    )
    assert report["status"] == "fail"


def test_a_compliant_plate_passes_every_applicable_rule() -> None:
    report = run([(20, 20, 8), (100, 20, 8), (20, 60, 8), (100, 60, 8)])
    assert report["status"] == "pass", [
        c for c in report["checks"] if c["status"] != "pass"
    ]
    assert report["applied_rules"] == 6 and all(
        c["configured"] for c in report["checks"]
    )


def test_thickness_size_diameter_and_count_rules() -> None:
    report = run(
        [(20, 20, 3), (100, 20, 25)] + [(20 + 5 * i, 70, 4) for i in range(5)],
        size=(160, 80, 4),
    )
    statuses = {c["id"]: c["status"] for c in report["checks"]}
    assert (
        statuses["rule_test_plate_rules_thickness"] == "fail"
    )  # 4 mm < 0.2 in = 5.08 mm
    assert (
        statuses["rule_test_plate_rules_size_x"] == "warn"
        and statuses["rule_test_plate_rules_size_y"] == "pass"
    )
    assert (
        statuses["rule_test_plate_rules_hole_diameters_1"] == "warn"
    )  # 3 mm below the 4 mm minimum
    assert (
        statuses["rule_test_plate_rules_hole_diameters_2"] == "warn"
    )  # 25 mm above the 20 mm maximum
    assert statuses["rule_test_plate_rules_few_holes"] == "warn"  # 7 holes
    assert by_rule(report, "thickness")[0]["measured"] == pytest.approx(4.0)


def test_edge_distance_is_not_computed_for_an_unknown_outline() -> None:
    report = run(
        [(5, 40, 8)], RuleContext(intent="create_mounting_plate", outline="unknown")
    )
    edge = by_rule(report, "hole_edge_distance")
    assert [c["status"] for c in edge] == ["unmeasured"] and edge[0]["measured"] is None
    assert by_rule(report, "thickness")[0]["status"] == "unmeasured"
    assert report["status"] != "pass"


def test_holes_that_are_not_along_z_are_not_judged_in_plane() -> None:
    data = inspection([(20, 20, 8), (60, 20, 8)])
    data["body"]["holes"][1]["axis"] = [1, 0, 0]
    report = evaluate_packs([pack()], measurements_from(data), PLATE)
    assert by_rule(report, "hole_edge_distance")[0]["status"] == "unmeasured"
    assert by_rule(report, "hole_spacing")[0]["status"] == "unmeasured"


def test_missing_measurements_are_unmeasured_never_pass() -> None:
    report = evaluate_packs([pack()], {}, PLATE)
    assert report["checks"] and all(
        c["status"] == "unmeasured" for c in report["checks"]
    )
    assert report["status"] == "warn"


def test_no_holes_is_marked_not_applicable() -> None:
    report = run([])
    edge = by_rule(report, "hole_edge_distance")[0]
    assert (
        edge["status"] == "pass"
        and edge["applicable"] is False
        and edge["measured"] is None
    )


def test_applies_to_filters_by_intent() -> None:
    report = run([(5, 40, 8)], RuleContext(intent="create_box", outline="rectangular"))
    assert by_rule(report, "hole_edge_distance") == [] and report["applied_rules"] == 5


def test_inches_are_converted_and_the_tolerance_is_linear() -> None:
    p = parse_pack(
        yaml.safe_dump(
            {
                "pack": {"id": "p", "version": 1, "title": "t"},
                "rules": [
                    {
                        "id": "s",
                        "title": "s",
                        "check": "bbox_max",
                        "severity": "fail",
                        "params": {"x": {"value": 1, "unit": "in"}},
                    }
                ],
            }
        )
    )
    ok = evaluate_packs([p], {"bbox_x": 25.4 + 0.005}, PLATE)
    assert ok["status"] == "pass"
    assert evaluate_packs([p], {"bbox_x": 25.4 + 0.5}, PLATE)["status"] == "fail"


def test_measurements_keep_the_box_corners_and_hole_axes() -> None:
    m = measurements_from(inspection([(1, 2, 3)]))
    assert m["bbox_min_mm"] == (0.0, 0.0, 0.0) and m["bbox_max_mm"] == (
        120.0,
        80.0,
        10.0,
    )
    assert m["hole_axes"] == [(0.0, 0.0, 1.0)]


# ---- format refusals -------------------------------------------------------------------------------------------
def doc(rule: dict[str, Any] | None = None, **top: Any) -> str:
    base = {
        "pack": {"id": "p", "version": 1, "title": "t"},
        "rules": [
            rule
            or {
                "id": "r",
                "title": "r",
                "check": "hole_count_max",
                "params": {"max": 4},
            }
        ],
    }
    base.update(top)
    return yaml.safe_dump(base)


def refused(text: str | bytes, why: str) -> CADError:
    with pytest.raises(CADError) as exc:
        parse_pack(text)
    assert (
        exc.value.code == ErrorCode.INVALID_PARAMETERS
        and exc.value.details["reason"] == why
    )
    return exc.value


@pytest.mark.parametrize(
    "rule",
    [
        {"id": "r", "title": "r", "check": "python_expression", "params": {"max": 4}},
        {
            "id": "r",
            "title": "r",
            "check": "hole_count_max",
            "params": {"max": 4, "when": "x > 1"},
        },
        {
            "id": "r",
            "title": "r",
            "check": "hole_count_max",
            "params": {"max": 4},
            "script": "print(1)",
        },
        {
            "id": "r",
            "title": "r",
            "check": "min_hole_edge_distance",
            "params": {"min": {"value": 3}},
        },
        {
            "id": "r",
            "title": "r",
            "check": "min_hole_edge_distance",
            "params": {"min": {"value": 3, "unit": "furlong"}},
        },
        {
            "id": "r",
            "title": "r",
            "check": "min_hole_edge_distance",
            "params": {"min": "__import__('os').system('id')"},
        },
        {
            "id": "r",
            "title": "r",
            "check": "min_hole_edge_distance",
            "params": {"min": {"value": "2 * d", "unit": "mm"}},
        },
        {
            "id": "r",
            "title": "r",
            "check": "min_hole_edge_distance",
            "params": {"min": {"value": -1, "unit": "mm"}},
        },
        {
            "id": "r",
            "title": "r",
            "check": "min_hole_edge_distance",
            "params": {"min": {"factor_of_hole_diameter": 0}},
        },
        {"id": "R R", "title": "r", "check": "hole_count_max", "params": {"max": 4}},
        {"id": "r", "title": "r", "check": "hole_diameter_range", "params": {}},
        {
            "id": "r",
            "title": "r",
            "check": "hole_diameter_range",
            "params": {
                "min": {"value": 9, "unit": "mm"},
                "max": {"value": 3, "unit": "mm"},
            },
        },
        {
            "id": "r",
            "title": "r",
            "check": "hole_count_max",
            "params": {"max": 4},
            "severity": "block",
        },
    ],
)
def test_rules_outside_the_closed_vocabulary_are_refused(rule: dict[str, Any]) -> None:
    refused(doc(rule), "bad_pack")


def test_bad_pack_errors_list_where_the_problem_is() -> None:
    err = refused(
        doc({"id": "r", "title": "r", "check": "nope", "params": {}}), "bad_pack"
    )
    assert err.details["problems"] and "rules" in err.details["problems"][0]["where"]


def test_yaml_tricks_are_refused() -> None:
    refused("pack: !!python/object/apply:os.system ['id']\nrules: []\n", "bad_yaml")
    refused("a: &x [1, 2]\nb: *x\n", "bad_yaml")
    refused("pack: {id: p, id: q}\n", "bad_yaml")
    refused("- just\n- a list\n", "bad_pack")
    refused("{unclosed", "bad_yaml")
    refused(b"\xff\xfe", "not_text")


def test_size_and_count_limits() -> None:
    refused("# " + "x" * MAX_PACK_BYTES, "too_large")
    many = [
        {"id": f"r{i}", "title": "r", "check": "hole_count_max", "params": {"max": 4}}
        for i in range(101)
    ]
    refused(
        yaml.safe_dump(
            {"pack": {"id": "p", "version": 1, "title": "t"}, "rules": many}
        ),
        "bad_pack",
    )
    ok = yaml.safe_dump(
        {"pack": {"id": "p", "version": 1, "title": "t"}, "rules": many[:100]}
    )
    assert len(parse_pack(ok).rules) == 100
    refused(
        yaml.safe_dump(
            {
                "pack": {"id": "p", "version": 1, "title": "t"},
                "rules": many[:2] + [{**many[0], "params": {"max": 4}}],
            }
        ),
        "bad_pack",
    )


def test_the_shipped_pack_file_parses() -> None:
    assert [r.id for r in pack().rules][:2] == ["hole_edge_distance", "hole_spacing"]
