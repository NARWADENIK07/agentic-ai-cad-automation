"""Pure conversion helpers (F22): verdicts, wording, provenance."""

import pytest

from engineering.conversion import (
    CONVERSION_LIMITS,
    HISTORY_FREE_LIMITATION,
    Facts,
    compare_round_trip,
    is_history_free,
    limitation_lines,
    limits_for,
    normalize_format,
    recognized_lines,
    report_from_runtime,
)

PLATE = Facts(size_mm=[120, 80, 10], volume_mm3=94869.0, solid_count=1)


def test_equal_facts_pass_and_each_difference_fails_alone():
    assert compare_round_trip("STEP", PLATE, PLATE).status == "pass"
    cases = {
        "bbox_x": PLATE.model_copy(update={"size_mm": [120.02, 80, 10]}),
        "volume": PLATE.model_copy(update={"volume_mm3": 94869.0 * 1.001}),
        "solid_count": PLATE.model_copy(update={"solid_count": 2}),
    }
    for check_id, after in cases.items():
        report = compare_round_trip("STEP", PLATE, after)
        assert report.status == "fail"
        assert [c.id for c in report.checks if c.status == "fail"] == [check_id]


def test_tolerance_edges():
    within = PLATE.model_copy(update={"size_mm": [120.009, 80, 10]})
    assert compare_round_trip("STEP", PLATE, within).status == "pass"
    over = PLATE.model_copy(update={"volume_mm3": 94869.0 * (1 + 1.1e-4)})
    assert compare_round_trip("STEP", PLATE, over).status == "fail"


def test_a_mesh_gets_the_looser_volume_tolerance_and_is_never_exact():
    after = PLATE.model_copy(update={"volume_mm3": 94869.0 * 1.004})
    assert compare_round_trip("STL", PLATE, after, mesh=True).status == "pass"
    assert compare_round_trip("STL", PLATE, after, mesh=False).status == "fail"
    report = compare_round_trip("STL", PLATE, PLATE, mesh=True)
    assert report.mesh and not report.exact


def test_the_app_overrules_a_runtime_that_says_pass_over_bad_numbers():
    raw = {
        "format": "STEP",
        "status": "pass",
        "mesh": False,
        "before": {
            "bbox_mm": {"size": [120, 80, 10]},
            "volume_mm3": 94869.0,
            "solid_count": 1,
        },
        "after": {
            "bbox_mm": {"size": [120, 80, 10]},
            "volume_mm3": 90000.0,
            "solid_count": 1,
        },
    }
    assert report_from_runtime(raw).status == "fail"


def test_wording_never_promises_history_and_marks_stl_inexact():
    for fmt in ("STEP", "IGES", "STL"):
        assert "feature history" in " ".join(CONVERSION_LIMITS[fmt]["loses"])
    assert (
        CONVERSION_LIMITS["STL"]["exact"] is False
        and CONVERSION_LIMITS["STL"]["mesh"] is True
    )
    assert limits_for("whatever")["exact"] is False
    assert (
        normalize_format(".stp") == "STEP"
        and normalize_format("igs") == "IGES"
        and normalize_format("fcstd") == "FCStd"
    )


def test_provenance_is_never_assumed():
    assert (
        not is_history_free(None)
        and not is_history_free({})
        and not is_history_free({"provenance": {}})
    )
    assert not is_history_free({"provenance": {"feature_history": "full"}})
    imported = {"provenance": {"feature_history": "none"}}
    assert is_history_free(imported) and limitation_lines(imported) == [
        HISTORY_FREE_LIMITATION
    ]
    assert limitation_lines({"provenance": {"feature_history": "full"}}) == []


def test_recognized_lines_are_always_labelled():
    inspection = {
        "provenance": {"feature_history": "none"},
        "recognized": {
            "features": [
                {
                    "type": "hole",
                    "diameter_mm": 8.0,
                    "confidence": "high",
                    "fit_residual_mm": 0.0,
                },
                {
                    "type": "extrusion",
                    "length_mm": 10.0,
                    "confidence": "low",
                    "fit_residual_mm": 0.02,
                },
            ],
            "unrecognized": {"face_count": 3, "by_surface": {"Cone": 3}},
        },
    }
    lines = recognized_lines(inspection)
    assert len(lines) == 3 and all(
        ln.startswith(("Recognized, not original", "Not recognized")) for ln in lines
    )
    assert (
        recognized_lines(
            {
                "provenance": {"feature_history": "full"},
                "recognized": inspection["recognized"],
            }
        )
        == []
    )


@pytest.mark.parametrize("name", ["STEP", "IGES", "STL", "FCStd"])
def test_every_format_has_a_summary(name):
    assert limits_for(name)["summary"]
