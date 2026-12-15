"""Translate an assembly IR (0.2) into ordered assembly operations (C5, C6; ADR D-034).

Pure data in, pure data out. Order: ``create_assembly``; ``insert_component`` for each component
that is not suppressed; ``place_component`` for each component whose pose is stated; ``add_joint``
for each joint that is not suppressed. A suppressed component takes its joints with it (listed in
``notes``). Nothing is guessed: a grounded component with no stated pose, or a joint with a null
face selector, is *blocked* and translation raises ``CLARIFICATION_REQUIRED`` naming each item.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError

from cad_engine.schemas.assembly import ASSEMBLY_PARAMS
from cad_ir.models.assembly import AssemblyIR
from cad_ir.translators.to_operations import PlannedOperation
from common.errors import CADError, ErrorCode


class AssemblyTranslation(BaseModel):
    operations: list[PlannedOperation]
    notes: list[str] = []
    blocked: dict[str, list[str]] = {}

    @property
    def ok(self) -> bool:
        return not self.blocked


def _mm(v: float) -> dict[str, Any]:
    return {"value": v, "unit": "mm"}


def _deg(v: float) -> dict[str, Any]:
    return {"value": v, "unit": "deg"}


def _validated(item_id: str, operation: str, params: dict[str, Any]) -> dict[str, Any]:
    try:
        ASSEMBLY_PARAMS[operation].model_validate(params)
    except ValidationError as exc:
        problems = [
            {"path": ".".join(str(x) for x in e["loc"]), "reason": e["type"]}
            for e in exc.errors()
        ]
        raise CADError(
            ErrorCode.CAD_IR_INVALID,
            f"Item {item_id!r} has values the {operation} operation does not accept.",
            details={"item_id": item_id, "problems": problems},
        ) from exc
    return params


def build_assembly_report(ir: AssemblyIR) -> AssemblyTranslation:
    """Plan the operations of everything that is complete. Never raises for blocked items."""
    notes: list[str] = []
    ops: list[PlannedOperation] = []

    def add(item_id: str, operation: str, params: dict[str, Any]) -> None:
        ops.append(
            PlannedOperation(
                step=len(ops),
                feature_id=item_id,
                operation=operation,
                params=_validated(item_id, operation, params),
            )
        )

    suppressed = {c.id for c in ir.components if c.suppressed}
    live = [c for c in ir.components if not c.suppressed]
    add("assembly", "create_assembly", {"label": ir.document.name})
    for c in live:
        add(
            c.id,
            "insert_component",
            {
                "component_id": c.id,
                "source_document": c.source_document,
                "grounded": c.grounded,
            },
        )
    for c in live:
        p = c.placement
        if p.position_mm is not None and p.rotation_deg is not None:
            add(
                c.id,
                "place_component",
                {
                    "component_id": c.id,
                    "position": dict(zip("xyz", map(_mm, p.position_mm), strict=True)),
                    "rotation": dict(
                        zip("xyz", map(_deg, p.rotation_deg), strict=True)
                    ),
                },
            )
    for j in ir.joints:
        if j.suppressed:
            notes.append(f"joint {j.id!r} is suppressed and was not translated")
            continue
        if j.component_a in suppressed or j.component_b in suppressed:
            notes.append(
                f"joint {j.id!r} was dropped because a component it connects is suppressed"
            )
            continue
        if j.blocked_by:
            continue
        add(
            j.id,
            "add_joint",
            {
                "joint_id": j.id,
                "type": j.type,
                "component_a": j.component_a,
                "component_b": j.component_b,
                "reference_a": j.reference_a.model_dump(mode="json"),
                "reference_b": j.reference_b.model_dump(mode="json"),  # type: ignore[union-attr]
            },
        )
    if live and not any(c.grounded for c in live):
        notes.append(
            "no component is grounded; the assembly has no fixed frame, so poses are only relative"
        )
    blocked = {k: v for k, v in ir.blockers().items() if k not in suppressed}
    return AssemblyTranslation(operations=ops, notes=notes, blocked=blocked)


def translate_assembly(ir: AssemblyIR) -> AssemblyTranslation:
    """Translate and require every item to be complete.

    Raises:
        CADError: ``CLARIFICATION_REQUIRED`` when a component or joint lacks a required value
            (``details.missing`` maps each item id to its missing fields); ``CAD_IR_INVALID`` when a
            stated value breaks an operation schema.
    """
    report = build_assembly_report(ir)
    if report.blocked:
        raise CADError(
            ErrorCode.CLARIFICATION_REQUIRED,
            "Some components or joints are missing values; they are not guessed.",
            details={"missing": report.blocked},
        )
    return report


__all__ = ["AssemblyTranslation", "build_assembly_report", "translate_assembly"]
