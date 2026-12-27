"""confirm_drawing (F25): pause until a person has confirmed every critical or uncertain drawing item.

The drawing was read before the graph by code (``engineering.drawing_intake``); its text never reaches a
prompt. This node only shows what was read, applies the person's decisions with code, and, when nothing is
pending, turns the confirmed items into ``extracted`` + ``confirmed`` requirements. The reply is
``{"confirmations": [{"item_id", "action", "value_mm"?, "field"?, "kind"?}], "unit"?: "mm" | "in"}`` or
``{"cancel": true}``. ``unit`` is the person's statement of the sheet unit when the drawing gave none.
"""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt
from pydantic import ValidationError

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import dump_requirements, error_dict, failure_update
from agent_core.graph.state import AgentState
from agent_core.requirements import FIELDS, MissingItem, Requirement
from common.errors import CADError, ErrorCode
from engineering.drawing_intake import (
    Confirmation,
    DrawingInterpretation,
    apply_confirmations,
    pending_confirmations,
    set_sheet_unit,
    to_requirements,
)

MAX_DRAWING_ROUNDS = 8


def drawing_view(interp: DrawingInterpretation) -> dict[str, Any]:
    """What a person sees: the source identity, every dimension item with its place, and what is pending."""
    return {
        "source": {
            "name": interp.source_name,
            "sha256": interp.source_sha256,
            "pages": interp.pages,
            "unit": interp.unit,
        },
        "items": [
            i.model_dump(mode="json")
            for i in interp.items
            if i.kind in ("length", "diameter", "radius")
        ],
        "pending": pending_confirmations(interp),
        "notes": list(interp.notes),
        "places_shown": interp.places_shown,
    }


def make_confirm_drawing(deps: AgentDeps):
    def confirm_drawing(state: AgentState) -> dict[str, Any]:
        if (state.get("intent") or {}).get("name") != "create_mounting_plate":
            return failure_update(
                error_dict(
                    ErrorCode.CAPABILITY_UNSUPPORTED,
                    "A drawing can only be used to create a mounting plate for now.",
                    intent=(state.get("intent") or {}).get("name"),
                )
            )
        try:
            interp = DrawingInterpretation.model_validate(
                state["drawing_interpretation"]
            )
        except (KeyError, ValidationError):
            return failure_update(
                error_dict(
                    ErrorCode.INVALID_PARAMETERS,
                    "The drawing data is not valid.",
                    reason="unreadable",
                )
            )
        round_no = int(state.get("drawing_round") or 0)
        if interp.ready:
            reqs = to_requirements(interp)
            return {
                "drawing_requirements": dump_requirements(reqs),
                "drawing_notice": None,
            }
        if round_no >= MAX_DRAWING_ROUNDS:
            return failure_update(
                error_dict(
                    ErrorCode.CLARIFICATION_REQUIRED,
                    "Some drawing values are still unconfirmed after several rounds.",
                    pending=interp.pending_ids,
                )
            )
        reply = interrupt(
            {
                "type": "drawing_confirmation",
                "request_id": state.get("request_id"),
                "notice": state.get("drawing_notice"),
                **drawing_view(interp),
            }
        )
        if not isinstance(reply, dict) or reply.get("cancel"):
            return {"status": "cancelled", "error": None}
        try:
            decisions = [
                Confirmation.model_validate(c) for c in reply.get("confirmations") or []
            ]
            base = (
                set_sheet_unit(interp, str(reply["unit"]))
                if reply.get("unit")
                else interp
            )
            updated = apply_confirmations(base, decisions)
        except (ValidationError, CADError) as exc:
            message = (
                exc.message
                if isinstance(exc, CADError)
                else "A confirmation was not valid."
            )
            return {"drawing_round": round_no + 1, "drawing_notice": message}
        return {
            "drawing_interpretation": updated.model_dump(mode="json"),
            "drawing_round": round_no + 1,
            "drawing_notice": None,
        }

    return confirm_drawing


def merge_drawing_requirements(
    requirements: dict[str, Requirement],
    issues: list[MissingItem],
    drawing: dict[str, Requirement],
) -> tuple[dict[str, Requirement], list[MissingItem]]:
    """Add confirmed drawing values. A field the request also states with another value becomes a question."""
    merged = dict(requirements)
    out_issues = list(issues)
    for field, dreq in drawing.items():
        mine = merged.get(field)
        if mine is None:
            merged[field] = dreq
            out_issues = [i for i in out_issues if i.field != field]
        elif mine.value != dreq.value:
            del merged[field]
            label = FIELDS[field].label if field in FIELDS else field
            out_issues = [i for i in out_issues if i.field != field] + [
                MissingItem(
                    field=field,
                    reason="conflict",
                    question=f"The request says {mine.value} for the {label} but the confirmed drawing says {dreq.value}. Which is right (with a unit)?",
                    details={"request": mine.value, "drawing": dreq.value},
                )
            ]
    return merged, out_issues
