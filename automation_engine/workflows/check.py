"""Validate a workflow definition (F27): registry, references, bounds, executor schemas."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from automation_engine.workflows.models import (
    MAX_PARAMETERS,
    MAX_STEPS,
    WorkflowDefinition,
)
from automation_engine.workflows.refs import resolve, terms_of, used_params, walk
from cad_engine.executor.primitives import (
    MODELING_OPERATIONS,
    PRIMITIVE_OPERATIONS,
    validate_params,
)
from common.errors import CADError, ErrorCode

# Exactly the 10 operations a workflow may contain (D-038). Assembly, drawing and read-only operations,
# ``inspect_document`` and ``modify_parameter`` (it edits an existing document) are not workflow steps.
_EXCLUDED = ("inspect_document", "modify_parameter")
WORKFLOW_OPERATIONS: tuple[str, ...] = (
    *PRIMITIVE_OPERATIONS,
    *(o for o in MODELING_OPERATIONS if o not in _EXCLUDED),
)


def _invalid(message: str, path: str, **details: Any) -> CADError:
    return CADError(
        ErrorCode.INVALID_PARAMETERS, message, details={"path": path, **details}
    )


def schema_error(exc: ValidationError) -> CADError:
    problems = [
        {"path": "/" + "/".join(str(p) for p in e["loc"]), "reason": e["type"]}
        for e in exc.errors()[:20]
    ]
    return CADError(
        ErrorCode.INVALID_PARAMETERS,
        "The workflow does not match the schema.",
        details={"problems": problems},
    )


def _named_features(operation: str, params: dict[str, Any]) -> list[str]:
    """The ids of the features that a pattern or a mirror repeats."""
    if operation not in ("add_linear_pattern", "add_polar_pattern", "add_mirror"):
        return []
    names = params.get("features")
    return [n for n in names if isinstance(n, str)] if isinstance(names, list) else []


def check_definition(defn: WorkflowDefinition) -> None:
    """Raise ``CADError`` when ``defn`` breaks a rule of C21. Nothing is changed."""
    if not defn.steps:
        raise _invalid("A workflow needs at least one step.", "/steps")
    if len(defn.steps) > MAX_STEPS or len(defn.parameters) > MAX_PARAMETERS:
        raise _invalid(
            "The workflow is too large.",
            "/steps",
            max_steps=MAX_STEPS,
            max_parameters=MAX_PARAMETERS,
        )
    ids = [p.id for p in defn.parameters]
    if len(set(ids)) != len(ids):
        raise _invalid("Parameter ids must be unique.", "/parameters")
    step_ids = [s.id for s in defn.steps]
    if len(set(step_ids)) != len(step_ids):
        raise _invalid("Step ids must be unique.", "/steps")
    exp_ids = [e.id for e in defn.expectations]
    if len(set(exp_ids)) != len(exp_ids):
        raise _invalid("Expectation ids must be unique.", "/expectations")

    sketches: set[str] = set()
    made: set[str] = set()
    for i, step in enumerate(defn.steps):
        path = f"/steps/{i}"
        if step.operation not in WORKFLOW_OPERATIONS:
            raise CADError(
                ErrorCode.UNKNOWN_OPERATION,
                "A step uses an operation that is not registered for workflows.",
                details={"path": f"{path}/operation", "operation": step.operation[:80]},
            )
        if step.operation == "create_sketch":
            sketch_id = step.params.get("sketch_id")
            if isinstance(sketch_id, str):
                sketches.add(sketch_id)
        elif step.operation in ("add_pad", "add_pocket", "add_revolve", "add_groove"):
            sketch_id = step.params.get("sketch_id")
            if isinstance(sketch_id, str) and sketch_id not in sketches:
                raise _invalid(
                    "A step refers to a sketch that no earlier step makes.",
                    f"{path}/params/sketch_id",
                )

        made.add(str(step.params.get("feature_id")))
        for name in _named_features(step.operation, step.params):
            if name not in made:
                raise _invalid(
                    "A step repeats a feature that no earlier step makes.",
                    f"{path}/params/features",
                )

    used: set[str] = set()
    areas: list[tuple[str, Any]] = [
        (f"/steps/{i}/params", s.params) for i, s in enumerate(defn.steps)
    ]
    areas += [
        (f"/expectations/{i}/expected", e.expected)
        for i, e in enumerate(defn.expectations)
    ]
    for base, value in areas:
        for path, ref in walk(value, base):
            for name, _ in terms_of(ref, path)[0]:
                if name not in ids:
                    raise _invalid(
                        "A reference names a parameter that is not declared.",
                        path,
                        parameter=name[:40],
                    )
        used |= used_params(value, base)
    unused = [i for i in ids if i not in used]
    if unused:
        raise _invalid(
            "A declared parameter is never used.", "/parameters", parameters=unused
        )

    # Content check with the defaults, only when every parameter has one (a default is never invented).
    if all(p.default is not None for p in defn.parameters):
        values = {
            p.id: float(p.default) for p in defn.parameters if p.default is not None
        }
        for i, step in enumerate(defn.steps):
            try:
                validate_params(
                    step.operation, resolve(step.params, values, f"/steps/{i}/params")
                )
            except CADError as exc:
                raise CADError(
                    exc.code,
                    exc.message,
                    details={
                        **(exc.details or {}),
                        "path": f"/steps/{i}/params",
                        "with": "defaults",
                    },
                ) from exc


def parse_workflow(data: Any) -> WorkflowDefinition:
    """Build and check a definition from a decoded JSON object. Raises ``CADError`` only."""
    if not isinstance(data, dict):
        raise _invalid("A workflow is a JSON object.", "")
    try:
        defn = WorkflowDefinition.model_validate(data)
    except ValidationError as exc:
        raise schema_error(exc) from exc
    check_definition(defn)
    return defn
