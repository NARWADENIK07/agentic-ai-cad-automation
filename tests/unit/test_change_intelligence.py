"""Change impact analysis core (F21): graph, comparison, analyzers, report, status machine."""

import copy

import pytest

from common.errors import CADError, ErrorCode
from engineering.change_intelligence import (
    REQUIRED_KINDS,
    AnalysisContext,
    ChangeRecord,
    affected_by,
    build_report,
    check_transition,
    compute_hash,
    dependency_map,
    owner_of,
    parameter_names,
    run_all,
)
from engineering.change_intelligence.models import DownstreamItem


def feat(fid, ftype, upstream=(), state="valid", **params):
    return {
        "id": fid,
        "name": fid,
        "type": ftype,
        "upstream": list(upstream),
        "state": state,
        "message": "",
        "parameters": params,
    }


def plate(hole_d=8.0, hole_state="valid", volume=95000.0, size=(120.0, 80.0, 10.0)):
    return {
        "body": {
            "id": "Body",
            "tip": "hole_1",
            "solid_count": 1,
            "volume_mm3": volume,
            "bounding_box_mm": {
                "min": [0, 0, 0],
                "max": list(size),
                "size": list(size),
            },
            "holes": [
                {
                    "diameter_mm": hole_d,
                    "center_mm": [10.0, 10.0, 0.0],
                    "axis": [0, 0, 1],
                    "depth_mm": 10.0,
                },
                {
                    "diameter_mm": 8.0,
                    "center_mm": [110.0, 10.0, 0.0],
                    "axis": [0, 0, 1],
                    "depth_mm": 10.0,
                },
            ],
        },
        "features": [
            feat("base_sketch", "sketch", dimensions={"plate_length": size[0]}),
            feat("base_pad", "pad", ["base_sketch"], length_mm=size[2]),
            feat(
                "hole_1_sketch",
                "sketch",
                [],
                dimensions={"diameter": hole_d, "x0": 10.0},
            ),
            feat(
                "hole_1",
                "pocket",
                ["hole_1_sketch", "base_pad"],
                state=hole_state,
                length_mm=10.0,
            ),
            feat("rim", "fillet", ["hole_1"], radius_mm=1.0),
        ],
    }


CHANGE = ChangeRecord(
    feature_id="hole_1", parameter="diameter", old_mm=8.0, new_mm=10.0
)


def test_dependency_map_drops_non_feature_upstream():
    data = plate()
    data["features"][0]["upstream"] = ["XY_Plane"]
    assert dependency_map(data)["base_sketch"] == []


def test_affected_by_is_transitive_and_ordered():
    data = plate()
    assert affected_by(data, "hole_1_sketch") == ["hole_1_sketch", "hole_1", "rim"]
    assert affected_by(data, "rim") == ["rim"]
    assert affected_by(data, "base_sketch") == [
        "base_sketch",
        "base_pad",
        "hole_1",
        "rim",
    ]


def test_affected_by_unknown_feature():
    with pytest.raises(CADError) as e:
        affected_by(plate(), "nope")
    assert e.value.code == ErrorCode.NOT_FOUND


def test_owner_of_resolves_like_modify_parameter():
    data = plate()
    assert owner_of(data, "hole_1", "diameter") == ("hole_1_sketch", 8.0)
    assert owner_of(data, "base_pad", "length") == ("base_pad", 10.0)
    assert owner_of(data, "base_pad", "plate_length") == ("base_sketch", 120.0)
    assert owner_of(data, "rim", "radius") == ("rim", 1.0)


@pytest.mark.parametrize(
    "fid,param", [("hole_1", "radius"), ("base_sketch", "nope"), ("ghost", "length")]
)
def test_owner_of_never_guesses(fid, param):
    with pytest.raises(CADError) as e:
        owner_of(plate(), fid, param)
    assert e.value.code == ErrorCode.NOT_FOUND


def test_parameter_names_lists_addressable_names():
    names = parameter_names(plate())
    assert (
        names["base_sketch"] == ["plate_length"]
        and names["rim"] == ["radius"]
        and names["hole_1"] == ["length"]
    )


def test_hole_diameter_change_report():
    before, after = plate(8.0), plate(10.0, volume=94214.0)
    report = build_report(
        document="plate",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=before,
        after=after,
        validation={"status": "pass", "checks": []},
        base_revision_id="rev_1",
    )
    assert report.outcome == "ok" and report.approvable
    assert [(i.id, i.relation, i.changed) for i in report.affected_features] == [
        ("hole_1_sketch", "edited", True),
        ("hole_1", "downstream", False),
        ("rim", "downstream", False),
    ]
    assert report.geometry.volume_mm3.delta == pytest.approx(-786.0)
    assert not report.geometry.bounding_box_mm.changed
    first, second = report.geometry.holes
    assert (
        first.flags == ["resized"]
        and first.after.diameter_mm == 10.0
        and second.flags == []
    )


def test_downstream_feature_that_errors_fails_the_report():
    report = build_report(
        document="plate",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=plate(),
        after=plate(10.0, hole_state="error"),
        validation={"status": "pass", "checks": []},
    )
    assert report.outcome == "failed" and not report.approvable
    assert report.error["code"] == "GEOMETRY_VALIDATION_FAILED" and report.error[
        "details"
    ]["features"] == ["hole_1"]
    flags = {i.id: i.flags for i in report.affected_features}
    assert "failed" in flags["hole_1"] and "state_changed" in flags["hole_1"]


def test_failed_validation_or_operation_error_is_not_approvable():
    r = build_report(
        document="d",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=plate(),
        after=plate(),
        validation={"status": "fail", "checks": []},
    )
    assert r.outcome == "failed" and not r.approvable
    r = build_report(
        document="d",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=plate(),
        after=None,
        error={
            "code": "EXECUTION_TIMEOUT",
            "message": "x",
            "retryable": True,
            "details": {},
        },
    )
    assert (
        r.outcome == "failed"
        and r.geometry is None
        and r.error["code"] == "EXECUTION_TIMEOUT"
    )
    assert [(i.id, i.flags) for i in r.affected_features] == [
        ("hole_1_sketch", ["not_evaluated"]),
        ("hole_1", ["not_evaluated"]),
        ("rim", ["not_evaluated"]),
    ]
    r = build_report(
        document="d",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=plate(),
        after=None,
    )
    assert r.outcome == "failed" and r.error["code"] == "EXECUTION_FAILED"


def test_lost_and_new_holes_are_flagged():
    after = plate(10.0)
    after["body"]["holes"] = after["body"]["holes"][:1] + [
        {"diameter_mm": 5.0, "center_mm": [60.0, 40.0, 0.0]}
    ]
    r = build_report(
        document="d",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=plate(),
        after=after,
    )
    flags = [h.flags for h in r.geometry.holes]
    assert flags[0] == ["resized"] and "moved" in flags[1] and len(flags) == 2


def test_lost_hole_is_a_visible_warning_not_silence():
    after = plate()
    after["body"]["holes"] = after["body"]["holes"][:1]
    r = build_report(
        document="d",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=plate(),
        after=after,
    )
    assert r.geometry.holes[1].flags == ["lost"] and r.outcome == "ok"
    assert [w["code"] for w in r.warnings] == ["HOLE_LOST"]


def test_moved_hole_flag():
    after = plate()
    after["body"]["holes"][0]["center_mm"] = [12.0, 10.0, 0.0]
    r = build_report(
        document="d",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=plate(),
        after=after,
    )
    assert r.geometry.holes[0].flags == ["moved"]


def test_a_report_with_the_old_hole_position_does_not_agree_with_a_new_run():
    """F33-HOLE-Z (D-049): a report reviewed before the fix is refused on apply (stale), never mixed."""
    from engineering.change_intelligence import reports_agree

    def report(z):
        after = plate(10.0)
        for h in after["body"]["holes"]:
            h["center_mm"] = [*h["center_mm"][:2], z]
        return build_report(
            document="plate",
            change=CHANGE,
            edited_feature="hole_1_sketch",
            before=plate(8.0),
            after=after,
            validation={"status": "pass", "checks": []},
        )

    assert reports_agree(report(0.0), report(0.0))
    assert not reports_agree(report(-10.0), report(0.0))


def test_unknown_downstream_is_not_analyzed_never_empty():
    r = build_report(
        document="d",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=plate(),
        after=plate(10.0),
    )
    kinds = {d.kind: d for d in r.downstream}
    assert tuple(kinds) == REQUIRED_KINDS
    assert kinds["features"].status == "analyzed" and kinds["features"].items
    for kind in REQUIRED_KINDS[1:]:
        assert (
            kinds[kind].status == "not_analyzed"
            and kinds[kind].reason
            and kinds[kind].items == []
        )


def test_analyzer_registry_extension_and_failure_isolation():
    ctx = AnalysisContext(plate(), "hole_1_sketch", "plate")
    ok = lambda c: DownstreamItem(kind="assemblies", status="analyzed", items=["asm_1"])  # noqa: E731

    def boom(c):
        raise RuntimeError("secret detail")

    items = {d.kind: d for d in run_all(ctx, {"assemblies": ok, "drawings": boom})}
    assert items["assemblies"].items == ["asm_1"]
    assert (
        items["drawings"].status == "not_analyzed"
        and "secret detail" not in items["drawings"].reason
    )
    assert (
        items["features"].status == "not_analyzed"
    )  # not in this registry: never silently empty


def test_hash_is_stable_and_detects_change_but_ignores_request_id():
    args = dict(
        document="d",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=plate(),
        after=plate(10.0),
    )
    a, b = build_report(**args), build_report(**args, change_request_id="chg_1")
    assert a.report_hash == b.report_hash == compute_hash(
        a
    ) and a.report_hash.startswith("sha256:")
    c = build_report(**{**args, "after": plate(10.5)})
    assert c.report_hash != a.report_hash


def test_report_does_not_mutate_inputs():
    before, after = plate(), plate(10.0)
    snap = copy.deepcopy((before, after))
    build_report(
        document="d",
        change=CHANGE,
        edited_feature="hole_1_sketch",
        before=before,
        after=after,
    )
    assert (before, after) == snap


@pytest.mark.parametrize(
    "cur,new",
    [
        ("draft", "analyzed"),
        ("analyzed", "approved"),
        ("approved", "applied"),
        ("approved", "stale"),
        ("stale", "analyzed"),
    ],
)
def test_allowed_transitions(cur, new):
    check_transition(cur, new)


@pytest.mark.parametrize(
    "cur,new",
    [
        ("draft", "approved"),
        ("analyzed", "applied"),
        ("applied", "analyzed"),
        ("rejected", "approved"),
        ("failed", "analyzed"),
        ("nope", "draft"),
    ],
)
def test_bad_transitions_rejected(cur, new):
    with pytest.raises(CADError) as e:
        check_transition(cur, new)
    assert e.value.code == ErrorCode.INVALID_OPERATION


# ---- dry run on the mock adapter ----------------------------------------------------------
from cad_adapters.base import AdapterConfig  # noqa: E402
from cad_adapters.mock import MockAdapter  # noqa: E402
from engineering.change_intelligence import ChangeSpec, run_dry_run  # noqa: E402


def mock_with_plate(tmp_path, effect=None):
    mock = MockAdapter()
    assert mock.connect(AdapterConfig(workspace_root=tmp_path.as_posix())).ok
    base = tmp_path / "base.FCStd"
    base.write_bytes(b"x")
    mock.inspections["t1_base"] = plate()

    def default(src, params):
        d = params["value"]["value"]
        return plate(
            d,
            volume=95000.0
            - 3.14159 * (d / 2) ** 2 * 10 * 2
            + 3.14159 * 16 * 10 * 2
            - 0,
        )

    mock.modify_effect = effect or default
    return mock, base


SPEC = ChangeSpec(
    document="plate", feature_id="hole_1", parameter="diameter", new_value_mm=10.0
)


def test_dry_run_reports_change_and_leaves_base_alone(tmp_path):
    mock, base = mock_with_plate(tmp_path)
    run = run_dry_run(mock, base, SPEC, "t1", base_revision_id="rev_1")
    assert run.report.outcome == "ok" and run.document == "t1_chg"
    assert run.report.change.old_mm == 8.0 and run.report.change.new_mm == 10.0
    assert run.report.base_revision_id == "rev_1"
    assert run.report.geometry.holes[0].flags == ["resized"]
    assert base.read_bytes() == b"x"
    op = mock.recorded[-1]
    assert (
        op.operation == "modify_parameter"
        and op.source.name == "t1_base"
        and op.target_name == "t1_chg"
    )


def test_dry_run_failed_operation_gives_failed_report_without_document(tmp_path):
    def breaks(src, params):
        raise CADError(
            ErrorCode.GEOMETRY_VALIDATION_FAILED, "Geometry validation failed."
        )

    mock, base = mock_with_plate(tmp_path, breaks)
    run = run_dry_run(mock, base, SPEC, "t1")
    assert (
        run.report.outcome == "failed"
        and not run.report.approvable
        and run.document is None
    )
    assert (
        run.report.error["code"] == "GEOMETRY_VALIDATION_FAILED"
        and run.report.geometry is None
    )
    assert "t1_chg" not in mock.documents


def test_dry_run_unknown_parameter_is_reported_not_guessed(tmp_path):
    mock, base = mock_with_plate(tmp_path)
    run = run_dry_run(mock, base, SPEC.model_copy(update={"parameter": "nope"}), "t1")
    assert run.report.outcome == "failed" and run.report.error["code"] == "NOT_FOUND"
    assert not [o for o in mock.recorded if o.operation == "modify_parameter"]


def test_dry_run_adapter_without_import_is_unsupported(tmp_path):
    class NoImport:
        pass

    run = run_dry_run(NoImport(), tmp_path / "b.FCStd", SPEC, "t1")  # type: ignore[arg-type]
    assert (
        run.report.outcome == "failed"
        and run.report.error["code"] == "CAPABILITY_UNSUPPORTED"
    )


def test_dry_run_tag_reuse_is_a_conflict_not_an_overwrite(tmp_path):
    mock, base = mock_with_plate(tmp_path)
    assert run_dry_run(mock, base, SPEC, "t1").report.outcome == "ok"
    again = run_dry_run(mock, base, SPEC, "t1")
    assert again.report.outcome == "failed" and again.report.error["code"] == "CONFLICT"


# ---- naming a parameter the way a user would ---------------------------------------------
from engineering.change_intelligence import addressable_parameters, find_parameter  # noqa: E402


def labels(hits):
    return [h["label"] for h in hits]


def test_addressable_parameters_cover_sketch_dimensions_and_own_values():
    got = {h["label"]: h["value_mm"] for h in addressable_parameters(plate())}
    assert got == {
        "base_sketch.plate_length (used by base_pad)": 120.0,
        "base_pad.length": 10.0,
        "hole_1_sketch.diameter (used by hole_1)": 8.0,
        "hole_1_sketch.x0 (used by hole_1)": 10.0,
        "hole_1.length": 10.0,
        "rim.radius": 1.0,
    }


@pytest.mark.parametrize(
    "wording,expected",
    [
        ("diameter", ["hole_1_sketch.diameter (used by hole_1)"]),
        ("Diameter", ["hole_1_sketch.diameter (used by hole_1)"]),
        ("hole diameter", ["hole_1_sketch.diameter (used by hole_1)"]),
        ("hole-diameter", ["hole_1_sketch.diameter (used by hole_1)"]),
        ("plate_length", ["base_sketch.plate_length (used by base_pad)"]),
        ("plate length", ["base_sketch.plate_length (used by base_pad)"]),
        ("pad length", ["base_pad.length"]),
        ("rim.radius", ["rim.radius"]),
        (
            "hole_1_sketch.diameter (used by hole_1)",
            ["hole_1_sketch.diameter (used by hole_1)"],
        ),
        ("radius", ["rim.radius"]),
    ],
)
def test_find_parameter_matches_user_wording(wording, expected):
    assert labels(find_parameter(plate(), wording)) == expected


def test_find_parameter_returns_every_candidate_when_ambiguous_and_nothing_when_unknown():
    assert labels(find_parameter(plate(), "length")) == [
        "base_pad.length",
        "hole_1.length",
    ]  # two owners: the caller must ask
    assert (
        find_parameter(plate(), "flange_radius") == []
    )  # ends in _radius, but nothing named flange: never a guess
    assert find_parameter(plate(), "") == []
    assert find_parameter({"features": []}, "diameter") == []


def test_an_exact_name_beats_a_looser_suffix_match():
    data = plate()
    data["features"].append(
        feat("extra_sketch", "sketch", [], dimensions={"hole_diameter": 5.0})
    )
    assert labels(find_parameter(data, "hole_diameter")) == [
        "extra_sketch.hole_diameter"
    ]


# ---- CH-8 (D-072): several changes in one dry run, and plain size words ----------------------
def _box(length=100.0, width=60.0, height=30.0, names=("box_length", "box_width")):
    dims = dict(zip(names, (length, width), strict=True))
    return {
        "features": [
            {"id": "base_sketch", "type": "sketch", "upstream": [], "state": "valid", "parameters": {"dimensions": dims}},
            {"id": "base_pad", "type": "pad", "upstream": ["base_sketch"], "state": "valid", "parameters": {"length_mm": height}},
        ],
        "body": {"volume_mm3": length * width * height, "holes": []},
        "validation": {"status": "pass", "checks": []},
    }  # fmt: skip


def _box_mock(tmp_path):
    mock = MockAdapter()
    assert mock.connect(AdapterConfig(workspace_root=tmp_path.as_posix())).ok
    base = tmp_path / "base.FCStd"
    base.write_bytes(b"x")
    mock.inspections["t1_base"] = _box()

    def effect(src, params):
        value = params["value"]["value"]
        if value == 999.0:
            raise CADError(ErrorCode.GEOMETRY_VALIDATION_FAILED, "It broke.")
        feats = {f["id"]: f["parameters"] for f in src["features"]}
        now = {
            **feats["base_sketch"]["dimensions"],
            "length": feats["base_pad"]["length_mm"],
        }
        now[params["parameter"]] = value
        return _box(now["box_length"], now["box_width"], now["length"])

    mock.modify_effect = effect
    return mock, base


def _specs(*rows):
    return [
        ChangeSpec(document="box", feature_id=f, parameter=p, new_value_mm=v)
        for f, p, v in rows
    ]


def test_several_changes_are_one_report_measured_at_the_end(tmp_path):
    mock, base = _box_mock(tmp_path)
    run = run_dry_run(
        mock, base,
        _specs(("base_sketch", "box_length", 120.0), ("base_sketch", "box_width", 80.0), ("base_pad", "length", 40.0)),
        "t1", operation_id="op_1",
    )  # fmt: skip
    r = run.report
    assert r.outcome == "ok" and run.document == "t1_chg" and r.report_version == 2
    assert [(c.old_mm, c.new_mm) for c in r.changes] == [(100, 120), (60, 80), (30, 40)]
    assert r.change == r.changes[0]
    assert (r.geometry.volume_mm3.before, r.geometry.volume_mm3.after) == (
        180000,
        384000,
    )
    assert [f.relation for f in r.affected_features] == ["edited", "edited"]
    assert len(set(run.operation_ids)) == 3 and run.operation_ids[0] == "op_1"
    ops = [o for o in mock.recorded if o.operation == "modify_parameter"]
    assert [(o.source.name, o.target_name) for o in ops] == [
        ("t1_base", "t1_c1"), ("t1_c1", "t1_c2"), ("t1_c2", "t1_chg"),
    ]  # fmt: skip


def test_the_first_failing_change_fails_all_and_is_named(tmp_path):
    mock, base = _box_mock(tmp_path)
    run = run_dry_run(
        mock, base,
        _specs(("base_sketch", "box_length", 120.0), ("base_sketch", "box_width", 999.0), ("base_pad", "length", 40.0)),
        "t1",
    )  # fmt: skip
    assert run.document is None and not run.report.approvable
    assert run.report.error["code"] == "GEOMETRY_VALIDATION_FAILED"
    assert "Change 2 of 3 (base_sketch.box_width)" in run.report.error["message"]
    assert len([o for o in mock.recorded if o.operation == "modify_parameter"]) == 2


def test_the_same_dimension_by_two_names_is_refused(tmp_path):
    mock, base = _box_mock(tmp_path)
    run = run_dry_run(
        mock, base,
        _specs(("base_sketch", "box_length", 120.0), ("base_pad", "box_length", 130.0)),
        "t1",
    )  # fmt: skip
    assert run.report.outcome == "failed" and run.document is None
    assert not [o for o in mock.recorded if o.operation == "modify_parameter"]


def test_a_report_of_version_1_still_reads_and_compares():
    from engineering.change_intelligence import ImpactReport, reports_agree

    new = build_report(
        document="plate", change=CHANGE, edited_feature="hole_1_sketch",
        before=plate(), after=plate(10.0), validation={"status": "pass", "checks": []},
    )  # fmt: skip
    old = new.model_dump(mode="json")
    old.pop("changes")
    old["report_version"] = 1
    stored = ImpactReport.model_validate(old)
    assert stored.all_changes == [CHANGE] and reports_agree(stored, new)


@pytest.mark.parametrize(
    ("names", "word", "label"),
    [
        (("box_length", "box_width"), "Length", "base_sketch.box_length"),
        (("box_length", "box_width"), "box width", "base_sketch.box_width"),
        (("box_length", "box_width"), "height", "base_pad.length"),
        (("plate_length", "plate_width"), "length", "base_sketch.plate_length"),
        (("plate_length", "plate_width"), "plate_thickness", "base_pad.length"),
        (("box_length", "box_width"), "thickness", None),
        (("plate_length", "plate_width"), "height", None),
        (("side_a", "side_b"), "length", None),
        (("side_a", "side_b"), "height", None),
    ],
)
def test_a_size_word_means_the_dimension_of_the_part_or_nothing(names, word, label):
    from engineering.change_intelligence import find_dimension

    found = find_dimension(_box(names=names), word)
    got = [f"{p['feature_id']}.{p['parameter']}" for p in found]
    assert got == ([label] if label else [])


def test_other_names_are_not_size_words():
    from engineering.change_intelligence import find_dimension

    assert find_dimension(_box(), "base_pad.length") is None
    assert find_dimension(_box(), "slot length") is None


# ---- CH-8: the measured size is compared with the requested one ------------------------------
def _sized(size, length=100.0, width=60.0, height=30.0, holes=()):
    part = _box(length, width, height)
    part["body"]["bounding_box_mm"] = {"size": list(size)}
    part["body"]["holes"] = [{"diameter_mm": d, "center_mm": [0, 0, 0]} for d in holes]
    if holes:
        part["features"] += [
            feat("hole_sketch", "sketch", dimensions={"diameter": holes[0], "x0": 5.0}),
            feat("hole", "pocket", ["hole_sketch"], length_mm=height),
        ]
    return part


def _run_to(tmp_path, before, after, *rows):
    mock = MockAdapter()
    assert mock.connect(AdapterConfig(workspace_root=tmp_path.as_posix())).ok
    base = tmp_path / "base.FCStd"
    base.write_bytes(b"x")
    mock.inspections["t1_base"] = before
    mock.modify_effect = lambda src, params: copy.deepcopy(after)
    return run_dry_run(mock, base, _specs(*rows), "t1")


def _requested(run):
    checks = run.report.validation["checks"]
    return [c["status"] for c in checks if c["id"].startswith("requested_")]


@pytest.mark.parametrize(
    ("feature", "parameter", "asked", "good", "bad"),
    [
        ("base_sketch", "box_length", 120.0, (120, 60, 30), (110, 60, 30)),
        ("base_sketch", "box_width", 80.0, (100, 80, 30), (100, 60, 30)),
        ("base_pad", "length", 40.0, (100, 60, 40), (100, 60, 2)),
    ],
)
def test_the_measured_size_must_be_the_requested_one(
    tmp_path, feature, parameter, asked, good, bad
):
    before = _sized((100, 60, 30))
    for size, status in ((good, "pass"), (bad, "fail")):
        folder = tmp_path / status
        folder.mkdir()
        run = _run_to(folder, before, _sized(size), (feature, parameter, asked))
        assert _requested(run) == [status]
        assert run.report.approvable == (status == "pass")
        assert (run.document is None) == (status == "fail")
        if status == "fail":
            error = run.report.error
            assert error["code"] == "GEOMETRY_VALIDATION_FAILED"
            assert f"{asked:g} mm" in error["message"]
            assert run.report.geometry is not None  # the user sees what was measured


def test_the_size_is_compared_with_the_tolerance(tmp_path):
    run = _run_to(tmp_path, _sized((100, 60, 30)), _sized((120.009, 60, 30)), ("base_sketch", "box_length", 120.0))  # fmt: skip
    assert _requested(run) == ["pass"]


@pytest.mark.parametrize(
    ("after", "status"),
    [
        ((10.0, 10.0), "pass"),
        ((10.0,), "fail"),
        ((), "fail"),
        ((9.0, 9.0), "fail"),
    ],
)
def test_every_changed_hole_must_have_the_requested_diameter(tmp_path, after, status):
    size = (100, 60, 30)
    run = _run_to(tmp_path, _sized(size, holes=(8.0, 8.0)), _sized(size, holes=after), ("hole_sketch", "diameter", 10.0))  # fmt: skip
    assert _requested(run) == [status]


def test_holes_of_another_feature_may_keep_their_diameter(tmp_path):
    size = (100, 60, 30)
    run = _run_to(tmp_path, _sized(size, holes=(8.0, 8.0, 8.0)), _sized(size, holes=(10.0, 10.0, 8.0)), ("hole_sketch", "diameter", 10.0))  # fmt: skip
    assert _requested(run) == ["pass"]


def test_what_cannot_be_measured_is_said_and_never_passed(tmp_path):
    size = (100, 60, 30)
    part = _sized(size, holes=(8.0,))
    run = _run_to(tmp_path, part, part, ("hole_sketch", "x0", 7.0))
    assert _requested(run) == ["unmeasured"] and run.report.approvable
    assert run.report.validation["status"] == "warn"


def test_a_part_that_was_already_larger_than_the_dimension_is_unmeasured(tmp_path):
    """Something else sticks out: the outer size is not this dimension."""
    before, after = _sized((150, 60, 30)), _sized((150, 60, 30))
    run = _run_to(tmp_path, before, after, ("base_sketch", "box_length", 120.0))
    assert _requested(run) == ["unmeasured"] and run.report.approvable
