"""Helpers for the F27 API tests."""

from __future__ import annotations

from typing import Any

from api_support import V1, Api

from agent_core.planning.plan import ExecutionPlan
from tests.unit.workflow_support import ORIGINAL, plate_parameters, plate_replacements, plate_workflow

NEW = {"plate_length": 150, "plate_width": 90, "plate_thickness": 12, "hole_diameter": 8, "edge_offset": 12}


def definition() -> dict[str, Any]:
    return plate_workflow().model_dump(mode="json")


def finished_flagship(api: Api, project: str) -> str:
    """Run the flagship request to completion on the MockAdapter; return its request id."""
    state = api.to_approval(project)
    done = api.post_settled(project, state["id"], "approve")
    assert done["status"] == "completed", done
    return state["id"]


def body_from_request(api: Api, project: str, rid: str, **extra: Any) -> dict[str, Any]:
    """Create-body that turns the flagship plan into the plate workflow (explicit places; nothing guessed)."""
    shown = api.client.get(f"{V1}/projects/{project}/requests/{rid}/plan").json()
    plan = ExecutionPlan.model_validate(shown["plan"])
    replacements = [r.model_dump(mode="json") for r in plate_replacements()]
    kinds = {"bbox_x": "plate_length", "bbox_y": "plate_width", "bbox_z": "plate_thickness"}
    replacements = [r for r in replacements if not r["pointer"].startswith("/expectations/")]
    for i, e in enumerate(plan.expectations):
        if e.type in kinds:
            replacements.append({"pointer": f"/expectations/{i}/expected", "ref": {"param": kinds[e.type]}})
    return {"from_request_id": rid, "name": "Mounting plate", "description": "From the flagship run.",
            "parameters": [p.model_dump(mode="json") for p in plate_parameters()], "replacements": replacements,
            "original_values": ORIGINAL, **extra}
