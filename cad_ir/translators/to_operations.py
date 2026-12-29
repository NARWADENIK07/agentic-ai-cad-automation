"""Translate CAD-IR into an ordered list of registered CAD operations (C5, C6).

Pure data in, pure data out: no CAD library, no adapter, nothing is executed. The
operation list runs as a chain: step 0 starts the part, each later step reads the
document the previous step wrote (the F03-F05 operations already work that way).

Supported feature types and their operations (``native`` = same name and meaning,
``translated`` = renamed or expanded, ``limited`` = executes with a stated caveat):

=================  ==============  ===========================================
IR feature type    Operation       Status
=================  ==============  ===========================================
box, cylinder      create_box,     native
                   create_cylinder
fillet, chamfer    create_fillet,  native
                   create_chamfer
rectangle_sketch   create_sketch   translated; limited if origin is not (0, 0)
circle_sketch      create_sketch   translated; limited if centre is not (0, 0)
extrude            add_pad         translated
pocket             add_pocket      translated
hole_pattern       add_hole        translated (explicit positions only)
=================  ==============  ===========================================

CAD-IR 0.3 (F38, D-091) adds ``sketch`` (create_sketch), ``datum_plane`` (create_datum_plane),
``revolve`` and ``groove`` (add_revolve, add_groove), and sketches on a face (``on``). Its first
solid feature may be a revolve. A sketch or datum plane on a face must depend on the solid
feature before it, because the face is chosen on that solid. Also ``linear_pattern``, ``polar_pattern``,
``mirror``, ``boss`` and ``hole`` (counterbore, countersink, thread; D-092). A pattern names its features by id.
``shell`` (add_shell, D-095) always states its direction.

Anything else, or a supported type used in a way the operations cannot express
(see ``_context_problems``), is ``unsupported`` and fails loudly. Nothing is
substituted. A feature with unknown parameters is never translated.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from cad_engine.schemas.features import ALL_MODELING_PARAMS
from cad_ir.feature_graph.graph import ancestors
from cad_ir.models.base import PART_SCHEMA_VERSION_03
from cad_ir.models.feature_types import (
    FIRST_SOLID_TYPES,
    PRIMITIVE_TYPES,
    PROFILE_TYPES,
    SKETCH_TYPES,
    SKETCH_TYPES_03,
    SOLID_TYPES_03,
)
from cad_ir.models.ir import CADIR, Feature
from cad_ir.models.values import is_ref, resolve
from common.errors import CADError, ErrorCode
from common.units import parse_quantity

TranslationStatus = Literal["native", "translated", "limited", "unsupported"]
_NATIVE = frozenset({"box", "cylinder", "fillet", "chamfer"})
_OPERATION = {
    "box": "create_box",
    "cylinder": "create_cylinder",
    "rectangle_sketch": "create_sketch",
    "circle_sketch": "create_sketch",
    "extrude": "add_pad",
    "pocket": "add_pocket",
    "hole_pattern": "add_hole",
    "fillet": "create_fillet",
    "chamfer": "create_chamfer",
}
_OPERATION_03 = {
    **_OPERATION,
    "sketch": "create_sketch",
    "datum_plane": "create_datum_plane",
    "revolve": "add_revolve",
    "groove": "add_groove",
    "linear_pattern": "add_linear_pattern",
    "polar_pattern": "add_polar_pattern",
    "mirror": "add_mirror",
    "boss": "add_boss",
    "shell": "add_shell",
    "hole": "add_hole",
}
_PLAIN_KEYS: dict[str, tuple[str, ...]] = {
    "linear_pattern": ("features", "directions"),
    "polar_pattern": ("features", "axis", "axis_of", "angle", "count", "reversed"),
    "mirror": ("features", "plane"),
    "boss": ("on", "diameter", "height", "positions"),
    "shell": ("open_faces", "thickness", "direction"),
    "hole": (
        "placement",
        "diameter",
        "counterbore",
        "countersink",
        "thread",
        "positions",
        "depth",
        "through_all",
        "reversed",
    ),
}
_ZERO_MM = {"value": 0.0, "unit": "mm"}


class PlannedOperation(BaseModel):
    """One registered operation call. ``params`` use C3 quantities; the executor validates them again."""

    step: int
    feature_id: str
    operation: str
    params: dict[str, Any]


class FeatureTranslation(BaseModel):
    feature_id: str
    type: str
    status: TranslationStatus
    operations: list[str] = []
    blocked_by: list[str] = []
    notes: list[str] = []


class TranslationReport(BaseModel):
    features: list[FeatureTranslation]
    operations: list[PlannedOperation]
    ignored: list[str] = []
    approval_blockers: list[str] = []

    @property
    def unsupported(self) -> list[FeatureTranslation]:
        return [f for f in self.features if f.status == "unsupported"]

    @property
    def blocked(self) -> list[FeatureTranslation]:
        return [f for f in self.features if f.blocked_by and f.status != "unsupported"]

    @property
    def ok(self) -> bool:
        return not self.unsupported and not self.blocked


# ----------------------------------------------------------------- context
def _context_problems(ir: CADIR, order: list[Feature]) -> dict[str, str]:
    """Reasons a supported type cannot be translated in this IR: ``{feature_id: reason}``."""
    by_id = {f.id: f for f in order}
    deps = ir.dependency_map()
    problems: dict[str, str] = {}
    primitives = [f for f in order if f.type in PRIMITIVE_TYPES]
    # 0.1 has none of the types that only 0.3 knows: there they are unsupported before this is asked.
    body = [
        f for f in order if f.type in SKETCH_TYPES_03 | SOLID_TYPES_03 | {"datum_plane"}
    ]
    if primitives and body:
        for f in body:
            problems[f.id] = (
                "a Part primitive (box/cylinder) cannot be continued with sketch, pad or hole operations"
            )
    for f in primitives[1:]:
        problems[f.id] = "only one primitive per CAD-IR can be translated"
    for f in order:
        if f.type in PROFILE_TYPES:
            sketch = by_id.get(f.inputs[0]) if len(f.inputs) == 1 else None
            if sketch is None or sketch.type not in SKETCH_TYPES_03:
                problems.setdefault(f.id, "needs exactly one sketch feature in inputs")
    new = ir.schema_version == PART_SCHEMA_VERSION_03
    first = FIRST_SOLID_TYPES if new else {"extrude"}
    previous: Feature | None = None
    for f in order:
        if f.id in problems:
            continue
        if f.type not in SOLID_TYPES_03:
            if f.parameters.get("on") is not None and (
                previous is None or previous.id not in ancestors(deps, f.id)
            ):
                problems[f.id] = (
                    "a face can only be chosen on the solid before it; "
                    + (
                        f"depend on {previous.id!r}"
                        if previous
                        else "there is none yet"
                    )
                )
            continue
        if previous is None and f.type not in first:
            problems[f.id] = (
                "the first solid feature must be an extrude"
                + (" or a revolve" if new else "")
                + "; there is no solid to modify yet"
            )
        elif previous is None and f.parameters.get("up_to") is not None:
            problems[f.id] = "there is no solid yet whose face it could reach"
        elif previous is not None and previous.id not in ancestors(deps, f.id):
            problems[f.id] = (
                f"must depend on the previous solid feature {previous.id!r} (no branching history)"
            )
        previous = f
    return problems


# ---------------------------------------------------------------- builders
def _quantities(ir: CADIR) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for p in ir.parameters:
        if p.value is not None:
            out[p.id] = (
                {"value": p.value, "unit": p.unit}
                if p.unit in ("mm", "deg")
                else p.value
            )
    return out


def _is_zero(point: dict[str, Any]) -> bool:
    try:
        return all(abs(parse_quantity(point[k]).to_mm()) < 1e-9 for k in ("x", "y"))
    except (KeyError, CADError, TypeError):
        return False


def _dimension(
    f: Feature,
    key: str,
    value: Any,
    used: dict[str, dict[str, Any]],
    a: dict,
    kind: str,
) -> dict:
    """A named dimensional constraint driven by parameter id (or ``<feature>_<key>``); repeats become ``equal``."""
    raw = f.parameters[key]
    name = raw["ref"] if is_ref(raw) else f"{f.id}_{key}"
    if name in used:
        return {"type": "equal", "a": used[name], "b": a}
    used[name] = a
    return {"type": kind, "name": name, "value": value, "a": a}


def _place(p: dict[str, Any]) -> dict[str, Any]:
    if p.get("on") is not None:
        return {"on": p["on"]}
    return {
        "plane": p.get("plane", "XY"),
        "plane_offset": p.get("plane_offset", _ZERO_MM),
    }


def _free_sketch(f: Feature, p: dict[str, Any]) -> dict[str, Any]:
    """A 0.3 ``sketch``. A dimension without a name gets the id of the parameter that drives it."""
    constraints = []
    raw_constraints = f.parameters.get("constraints") or []
    for raw, given in zip(raw_constraints, p.get("constraints") or [], strict=True):
        item = dict(given)
        value = raw.get("value")
        if "name" not in item and is_ref(value):
            item["name"] = value["ref"]
        constraints.append(item)
    return {
        "sketch_id": f.id,
        **_place(p),
        "geometry": p["geometry"],
        "constraints": constraints,
    }


def _sketch(f: Feature, p: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    used: dict[str, dict[str, Any]] = {}
    notes: list[str] = []
    if f.type == "rectangle_sketch":
        anchor = p["origin"]
        geometry = [
            {
                "type": "rectangle",
                "origin": anchor,
                "width": p["width"],
                "height": p["height"],
            }
        ]
        constraints = [
            {"type": "fix", "a": {"geometry": 0, "part": "sw"}},
            _dimension(
                f,
                "width",
                p["width"],
                used,
                {"geometry": 0, "part": "bottom"},
                "distance",
            ),
            _dimension(
                f,
                "height",
                p["height"],
                used,
                {"geometry": 0, "part": "left"},
                "distance",
            ),
        ]
    else:
        anchor = p["center"]
        geometry = [{"type": "circle", "center": anchor, "radius": p["radius"]}]
        constraints = [
            {"type": "fix", "a": {"geometry": 0, "part": "center"}},
            _dimension(
                f,
                "radius",
                p["radius"],
                used,
                {"geometry": 0, "part": "edge"},
                "radius",
            ),
        ]
    if not _is_zero(anchor):
        notes.append("position is pinned with a fixed point, not driven by a parameter")
    params = {
        "sketch_id": f.id,
        **_place(p),
        "geometry": geometry,
        "constraints": constraints,
    }
    return params, notes


def _extrusion(f: Feature, p: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {"feature_id": f.id, "sketch_id": f.inputs[0]}
    for key in ("length", "through_all", "up_to", "reversed", "midplane"):
        if p.get(key) is not None:
            params[key] = p[key]
    return params


def _plain(f: Feature, p: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    params: dict[str, Any] = {"feature_id": f.id}
    params.update({k: p[k] for k in keys if p.get(k) is not None})
    return params


def _build(f: Feature, p: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    if f.type == "box":
        return {k: p[k] for k in ("length", "width", "height")}, []
    if f.type == "cylinder":
        return {k: p[k] for k in ("radius", "height")}, []
    if f.type in SKETCH_TYPES:
        return _sketch(f, p)
    if f.type in ("extrude", "pocket"):
        return _extrusion(f, p), []
    if f.type == "sketch":
        return _free_sketch(f, p), []
    if f.type == "datum_plane":
        return _plain(f, p, ("plane", "on", "offset", "tilt")), []
    if f.type in ("revolve", "groove"):
        params = _plain(f, p, ("axis", "angle", "reversed"))
        return {**params, "sketch_id": f.inputs[0]}, []
    if f.type in _PLAIN_KEYS:
        return _plain(f, p, _PLAIN_KEYS[f.type]), []
    if f.type == "hole_pattern":
        return _plain(
            f,
            p,
            ("placement", "diameter", "positions", "depth", "through_all", "reversed"),
        ), []
    if f.type == "fillet":
        return _plain(f, p, ("selector", "radius")), []
    return _plain(f, p, ("selector", "size")), []


def _invalid(f: Feature, exc: Exception) -> CADError:
    if isinstance(exc, ValidationError):
        problems = [
            {"path": ".".join(str(x) for x in e["loc"]), "reason": e["type"]}
            for e in exc.errors()
        ]
    else:
        problems = [{"path": "", "reason": getattr(exc, "message", str(exc))}]
    return CADError(
        ErrorCode.CAD_IR_INVALID,
        f"Feature {f.id!r} ({f.type}) has parameters the operation does not accept.",
        details={"feature_id": f.id, "problems": problems},
    )


# ------------------------------------------------------------------ public
def build_report(ir: CADIR) -> TranslationReport:
    """Classify every feature and plan the operations of the translatable ones. Never raises for status.

    Raises:
        CADError: ``CAD_IR_INVALID`` when a ready feature's values break the operation's
            schema (for example a length without a unit).
    """
    order = ir.ordered_features()
    table = _OPERATION_03 if ir.schema_version == PART_SCHEMA_VERSION_03 else _OPERATION
    context = _context_problems(ir, order)
    quantities = _quantities(ir)
    features: list[FeatureTranslation] = []
    operations: list[PlannedOperation] = []
    blocked_ids: set[str] = set()

    for f in order:
        if f.type not in table:
            features.append(
                FeatureTranslation(
                    feature_id=f.id,
                    type=f.type,
                    status="unsupported",
                    notes=[
                        f"feature type {f.type!r} is not in the v{ir.schema_version} subset"
                    ],
                )
            )
            continue
        base: TranslationStatus = "native" if f.type in _NATIVE else "translated"
        if f.id in context:
            features.append(
                FeatureTranslation(
                    feature_id=f.id,
                    type=f.type,
                    status="unsupported",
                    notes=[context[f.id]],
                )
            )
            continue
        blocked = list(f.blocked_by) + [
            f"feature:{d}" for d in f.depends_on if d in blocked_ids
        ]
        if blocked:
            blocked_ids.add(f.id)
            features.append(
                FeatureTranslation(
                    feature_id=f.id, type=f.type, status=base, blocked_by=blocked
                )
            )
            continue
        try:
            resolved = {k: resolve(v, quantities) for k, v in f.parameters.items()}
            params, notes = _build(f, resolved)
            op = table[f.type]
            if op in ALL_MODELING_PARAMS:
                ALL_MODELING_PARAMS[op].model_validate(params)
            else:
                for key, raw in params.items():
                    parse_quantity(raw, name=key).to_mm(allow_negative=False)
        except (ValidationError, CADError, KeyError) as exc:
            raise _invalid(f, exc) from exc
        status: TranslationStatus = "limited" if notes else base
        operations.append(
            PlannedOperation(
                step=len(operations), feature_id=f.id, operation=op, params=params
            )
        )
        features.append(
            FeatureTranslation(
                feature_id=f.id,
                type=f.type,
                status=status,
                operations=[op],
                notes=notes,
            )
        )

    ignored = [f"constraint:{c.id}" for c in ir.constraints] + [
        f"validation_expectation:{e.id}" for e in ir.validation_expectations
    ]
    return TranslationReport(
        features=features,
        operations=operations,
        ignored=ignored,
        approval_blockers=ir.approval_blockers(),
    )


def translate_to_operations(ir: CADIR) -> TranslationReport:
    """Translate and require the whole IR to be translatable.

    Raises:
        CADError: ``CAPABILITY_UNSUPPORTED`` if any feature is unsupported (details name
            each feature and why); ``CLARIFICATION_REQUIRED`` if any feature is blocked by
            missing parameters (details list what is missing). Unsupported wins.
    """
    report = build_report(ir)
    if report.unsupported:
        raise CADError(
            ErrorCode.CAPABILITY_UNSUPPORTED,
            "Some features cannot be translated to operations.",
            details={
                "features": [
                    {"id": f.feature_id, "type": f.type, "notes": f.notes}
                    for f in report.unsupported
                ]
            },
        )
    if report.blocked:
        raise CADError(
            ErrorCode.CLARIFICATION_REQUIRED,
            "Some features are missing parameters.",
            details={"missing": {f.feature_id: f.blocked_by for f in report.blocked}},
        )
    return report


__all__ = [
    "FeatureTranslation",
    "PlannedOperation",
    "TranslationReport",
    "build_report",
    "translate_to_operations",
]
