"""F27 workflow definitions: create from a plan, instantiate, validate, import and export. No CAD, no database."""

from __future__ import annotations

import json
import random

import pytest

from automation_engine.workflows import (
    WORKFLOW_OPERATIONS,
    Replacement,
    content_hash,
    export_workflow,
    import_workflow,
    instantiate,
    parse_workflow,
    workflow_from_plan,
)
from common.errors import CADError, ErrorCode
from tests.unit.workflow_support import (
    ORIGINAL,
    P,
    length,
    plate_parameters,
    plate_plan,
    plate_replacements,
    plate_workflow,
)

RID = "req_" + "b" * 32


def code(exc: pytest.ExceptionInfo[CADError]) -> ErrorCode:
    return exc.value.code


def test_the_registry_is_exactly_the_creation_and_modeling_operations() -> None:
    assert set(WORKFLOW_OPERATIONS) == {
        "create_box",
        "create_cylinder",
        "create_sphere",
        "create_cone",
        "create_sketch",
        "add_pad",
        "add_pocket",
        "add_hole",
        "create_fillet",
        "create_chamfer",
        "create_datum_plane",
        "add_revolve",
        "add_groove",
        "add_linear_pattern",
        "add_polar_pattern",
        "add_mirror",
        "add_boss",
        "add_shell",
    }


def test_original_values_reproduce_the_original_plan_steps() -> None:
    plan, wf = plate_plan(), plate_workflow()
    again = instantiate(wf, ORIGINAL, request_id=RID, document_name="plate")
    assert [(s.operation, s.params) for s in again.steps] == [
        (s.operation, s.params) for s in plan.steps
    ]
    assert [e.expected for e in again.expectations] == [
        e.expected for e in plan.expectations
    ]
    assert again.risk == "low" and again.assumptions == []


def test_changed_dimensions_move_every_dependent_number() -> None:
    wf = plate_workflow()
    values = {
        "plate_length": 150.0,
        "plate_width": 90.0,
        "plate_thickness": 12.0,
        "hole_diameter": 8.0,
        "edge_offset": 12.0,
    }
    plan = instantiate(wf, values, request_id=RID, document_name="plate2")
    sketch, pad, holes = (s.params for s in plan.steps)
    assert (
        sketch["geometry"][0]["width"]["value"] == 150.0
        and sketch["geometry"][0]["height"]["value"] == 90.0
    )
    assert [
        c["value"]["value"] for c in sketch["constraints"] if c["type"] == "distance"
    ] == [150.0, 90.0]
    assert pad["length"]["value"] == 12.0
    assert [(p["x"]["value"], p["y"]["value"]) for p in holes["positions"]] == [
        (12, 12),
        (138, 12),
        (12, 78),
        (138, 78),
    ]
    assert [e.expected for e in plan.expectations[:3]] == [150.0, 90.0, 12.0]
    assert (
        plan.steps[0].operation_id
        != instantiate(wf, values, request_id=RID, document_name="plate2")
        .steps[0]
        .operation_id
    )


def test_a_missing_value_is_asked_for_never_invented() -> None:
    with pytest.raises(CADError) as exc:
        instantiate(
            plate_workflow(), {"plate_length": 100}, request_id=RID, document_name="p"
        )
    assert code(exc) is ErrorCode.MISSING_REQUIRED_PARAMETER
    assert exc.value.details["parameters"] == [
        "plate_width",
        "plate_thickness",
        "hole_diameter",
        "edge_offset",
    ]


def test_a_default_is_shown_as_an_assumption() -> None:
    wf = plate_workflow(default=True)
    plan = instantiate(wf, {"plate_length": 100}, request_id=RID, document_name="p")
    assert (
        len(plan.assumptions) == 4
        and plan.parameters[0].confirmed
        and not plan.parameters[1].confirmed
    )


@pytest.mark.parametrize(
    "values",
    [
        {"plate_length": 5},
        {"plate_length": 5000},
        {"nope": 1},
        {"plate_length": "120"},
        {"plate_length": True},
    ],
)
def test_bad_values_are_refused(values: dict) -> None:
    with pytest.raises(CADError) as exc:
        instantiate(
            plate_workflow(default=True), values, request_id=RID, document_name="p"
        )
    assert code(exc) is ErrorCode.INVALID_PARAMETERS


def test_a_result_the_executor_would_refuse_is_refused_before_any_run() -> None:
    from automation_engine.workflows import WorkflowDefinition, WorkflowStep

    box = WorkflowDefinition(
        name="box",
        parameters=[length("size", "Size", -10, 10)],
        steps=[
            WorkflowStep(
                id="box",
                operation="create_box",
                params={
                    "length": {"value": {"param": "size"}, "unit": "mm"},
                    "width": {"value": 5, "unit": "mm"},
                    "height": {"value": 5, "unit": "mm"},
                },
            )
        ],
    )
    parse_workflow(
        box.model_dump(mode="json")
    )  # no default, so only the structure is checked
    assert (
        instantiate(box, {"size": 4}, request_id=RID, document_name="b")
        .steps[0]
        .params["length"]["value"]
        == 4
    )
    with pytest.raises(CADError):
        instantiate(box, {"size": -5}, request_id=RID, document_name="b")


def test_a_pattern_step_repeats_only_what_an_earlier_step_makes() -> None:
    from automation_engine.workflows import WorkflowDefinition, WorkflowStep

    def mm(v: float) -> dict:
        return {"value": v, "unit": "mm"}

    hole = WorkflowStep(
        id="hole",
        operation="add_hole",
        params={
            "feature_id": "h",
            "placement": {"on": {"normal": "+Z", "at": "max"}},
            "positions": [{"x": mm(5), "y": mm(5)}],
            "through_all": True,
            "thread": {"size": "M8"},
        },
    )
    row = WorkflowStep(
        id="row",
        operation="add_linear_pattern",
        params={
            "feature_id": "p",
            "features": ["h"],
            "directions": [{"axis": "X", "spacing": mm(20), "count": 3}],
        },
    )

    def check(*steps: WorkflowStep) -> None:
        wf = WorkflowDefinition(name="row", parameters=[], steps=list(steps))
        parse_workflow(wf.model_dump(mode="json"))

    check(hole, row)
    with pytest.raises(CADError) as exc:
        check(row, hole)
    assert exc.value.details["path"] == "/steps/0/params/features"


def test_a_workflow_that_would_not_reproduce_the_plan_is_not_saved() -> None:
    with pytest.raises(CADError) as exc:
        workflow_from_plan(
            plate_plan(),
            name="x",
            description="",
            parameters=plate_parameters(),
            replacements=plate_replacements(),
            original_values={**ORIGINAL, "edge_offset": 11.0},
        )
    assert code(exc) is ErrorCode.PLAN_INVALID


@pytest.mark.parametrize(
    "pointer", ["/steps/9/params/x", "/steps/0/params/plane", "/steps/0/params/nothing"]
)
def test_a_replacement_must_point_at_an_existing_number(pointer: str) -> None:
    with pytest.raises(CADError) as exc:
        workflow_from_plan(
            plate_plan(),
            name="x",
            description="",
            parameters=plate_parameters(),
            replacements=[Replacement(pointer=pointer, ref=P("plate_length"))],
            original_values=ORIGINAL,
        )
    assert code(exc) is ErrorCode.INVALID_PARAMETERS


def test_the_same_place_cannot_be_replaced_twice() -> None:
    reps = plate_replacements()
    with pytest.raises(CADError):
        workflow_from_plan(
            plate_plan(),
            name="x",
            description="",
            parameters=plate_parameters(),
            replacements=[*reps, reps[0]],
            original_values=ORIGINAL,
        )


# ---- import and export --------------------------------------------------------------
def test_export_then_import_gives_the_same_workflow_without_ids() -> None:
    wf = plate_workflow()
    text = export_workflow(wf)
    assert "req_" not in text and "proj_" not in text and "usr_" not in text
    back = import_workflow(text)
    assert back.model_copy(update={"source": wf.source}) == wf
    assert json.loads(text)["content_hash"] == content_hash(
        back.model_copy(update={"source": back.source})
    )


def _file(mutate) -> str:  # noqa: ANN001
    doc = json.loads(export_workflow(plate_workflow()))
    mutate(doc)
    return json.dumps(doc)


def _drop_hash(doc: dict) -> None:
    doc.pop("content_hash", None)


@pytest.mark.parametrize(
    "name,mutate,expected",
    [
        (
            "unregistered operation",
            lambda d: (
                _drop_hash(d),
                d["workflow"]["steps"][0].update(operation="run_macro"),
            ),
            ErrorCode.UNKNOWN_OPERATION,
        ),
        (
            "assembly operation",
            lambda d: (
                _drop_hash(d),
                d["workflow"]["steps"][0].update(operation="create_assembly"),
            ),
            ErrorCode.UNKNOWN_OPERATION,
        ),
        (
            "modify_parameter",
            lambda d: (
                _drop_hash(d),
                d["workflow"]["steps"][0].update(operation="modify_parameter"),
            ),
            ErrorCode.UNKNOWN_OPERATION,
        ),
        (
            "unknown key",
            lambda d: (_drop_hash(d), d["workflow"].update(script="import os")),
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            "undeclared parameter",
            lambda d: (
                _drop_hash(d),
                d["workflow"]["steps"][1]["params"]["length"].update(
                    value={"param": "ghost"}
                ),
            ),
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            "unused parameter",
            lambda d: (
                _drop_hash(d),
                d["workflow"]["parameters"].append(
                    {
                        "id": "spare",
                        "label": "Spare",
                        "kind": "length",
                        "unit": "mm",
                        "default": None,
                        "min": 1,
                        "max": 2,
                    }
                ),
            ),
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            "hash mismatch",
            lambda d: d["workflow"].update(name="Other"),
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            "default out of range",
            lambda d: (
                _drop_hash(d),
                d["workflow"]["parameters"][0].update(default=5000),
            ),
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            "control characters",
            lambda d: (_drop_hash(d), d["workflow"].update(description="a\x07b")),
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            "no steps",
            lambda d: (_drop_hash(d), d["workflow"].update(steps=[])),
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            "bad reference key",
            lambda d: (
                _drop_hash(d),
                d["workflow"]["steps"][1]["params"]["length"].update(
                    value={"param": "plate_thickness", "code": "x"}
                ),
            ),
            ErrorCode.INVALID_PARAMETERS,
        ),
        (
            "dangling sketch",
            lambda d: (
                _drop_hash(d),
                d["workflow"]["steps"][1]["params"].update(sketch_id="nope"),
            ),
            ErrorCode.INVALID_PARAMETERS,
        ),
        ("wrong shape", lambda d: d.update(extra=1), ErrorCode.INVALID_PARAMETERS),
    ],
)
def test_a_bad_file_is_rejected_and_names_the_problem(
    name: str, mutate, expected: ErrorCode
) -> None:  # noqa: ANN001
    with pytest.raises(CADError) as exc:
        import_workflow(_file(mutate))
    assert code(exc) is expected, name


def test_hash_mismatch_reason_is_reported() -> None:
    with pytest.raises(CADError) as exc:
        import_workflow(_file(lambda d: d["workflow"].update(name="Other")))
    assert exc.value.details["reason"] == "hash_mismatch"


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"[]",
        b"not json",
        b'{"workflow": {"a": 1, "a": 2}}',
        b'{"workflow": {"x": NaN}}',
        b"\xff\xfe",
        b"[" * 100000,
        b'"text"',
    ],
)
def test_garbage_is_not_json_for_us(raw: bytes) -> None:
    with pytest.raises(CADError) as exc:
        import_workflow(raw)
    assert code(exc) is ErrorCode.INVALID_PARAMETERS


def test_an_oversize_file_is_refused_before_parsing() -> None:
    with pytest.raises(CADError) as exc:
        import_workflow(b" " * (256 * 1024 + 1))
    assert exc.value.details["reason"] == "too_large"


def test_defaults_that_the_executor_would_refuse_are_caught_on_import() -> None:
    from automation_engine.workflows import WorkflowDefinition, WorkflowStep

    bad = WorkflowDefinition(
        name="box",
        parameters=[length("size", "Size", -10, 10, -5)],
        steps=[
            WorkflowStep(
                id="box",
                operation="create_box",
                params={
                    "length": {"value": {"param": "size"}, "unit": "mm"},
                    "width": {"value": 5, "unit": "mm"},
                    "height": {"value": 5, "unit": "mm"},
                },
            )
        ],
    )
    with pytest.raises(CADError) as exc:
        parse_workflow(bad.model_dump(mode="json"))
    assert exc.value.details["with"] == "defaults"


def test_random_damage_only_ever_raises_cad_error() -> None:
    rng = random.Random(27)
    base = json.loads(export_workflow(plate_workflow()))
    junk = [
        None,
        1,
        -1,
        1e999,
        "x",
        "",
        [],
        {},
        {"param": 1},
        {"terms": []},
        True,
        "\x00",
    ]

    def paths(node, prefix=()):  # noqa: ANN001, ANN202
        yield prefix
        if isinstance(node, dict):
            for k, v in node.items():
                yield from paths(v, (*prefix, k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                yield from paths(v, (*prefix, i))

    all_paths = [p for p in paths(base) if p]
    for _ in range(400):
        doc = json.loads(json.dumps(base))
        doc.pop("content_hash")
        for _ in range(rng.randint(1, 3)):
            path = rng.choice(all_paths)
            node = doc
            try:
                for part in path[:-1]:
                    node = node[part]
                if rng.random() < 0.2:
                    del node[path[-1]]
                else:
                    node[path[-1]] = rng.choice(junk)
            except (KeyError, IndexError, TypeError):
                continue
        try:
            import_workflow(json.dumps(doc).replace("1e999", "1e308"))
        except CADError:
            pass
