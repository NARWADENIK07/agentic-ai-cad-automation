"""Risk and approval policy (CONTRACTS C12). Code, not a prompt.

| risk   | approval                                                   |
|--------|------------------------------------------------------------|
| read   | none                                                       |
| low    | required, unless the user enabled low-risk auto-run        |
| modify | always                                                     |
| high   | always, with explicit confirmation                         |

A plan with an assumed (``default``) or unconfirmed parameter always needs approval
and shows the assumption, whatever its risk. So does every plan that an assistant proposed (F58), and every whole part
that a model drafted (F39, D-103).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from agent_core.planning.plan import ExecutionPlan
from agent_core.requirements.part_shapes import CREATE_PART


class PolicyDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    risk: str
    approval_required: bool
    explicit_confirmation: bool = False
    reasons: list[str] = Field(default_factory=list)


def decide_policy(
    plan: ExecutionPlan,
    *,
    auto_run_low_risk: bool = False,
    by_assistant: bool = False,
) -> PolicyDecision:
    """Decide whether a human must approve ``plan`` before anything runs."""
    reasons: list[str] = []
    risk = plan.risk
    required = True
    if risk == "read":
        required = False
    elif risk == "low":
        if auto_run_low_risk:
            required = False
        else:
            reasons.append("Low-risk auto-run is off; approval is required.")
    elif risk == "modify":
        reasons.append(
            "The plan edits an existing document; approval is always required."
        )
    else:
        reasons.append(
            "High-risk plan; approval with explicit confirmation is always required."
        )
    if by_assistant:
        required = True
        reasons.append("An assistant proposed this; a person must approve it.")
    if plan.intent == CREATE_PART:
        required = True
        reasons.append("This is a new shape; a person must always approve it.")
    if plan.assumptions:
        required = True
        reasons.extend(
            f"Assumption: {a.removeprefix('Assumed: ')}" for a in plan.assumptions
        )
    return PolicyDecision(
        risk=risk,
        approval_required=required,
        explicit_confirmation=risk == "high",
        reasons=reasons,
    )
