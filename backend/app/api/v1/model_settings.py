"""The model of a project, its budget and its usage (F36)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from backend.app.api.deps import ModelSettings
from backend.app.services.model_access import ModelPolicy

router = APIRouter(prefix="/projects/{project_id}", tags=["Models"])
DAY = "UTC day like 2026-12-26, inclusive."


@router.get("/settings/models")
def get_model_settings(project_id: str, models: ModelSettings) -> dict[str, Any]:
    """The policy, the model it leads to, and what the server offers (admin and owner). Never a key."""
    return models.get(project_id)


@router.put("/settings/models")
def set_model_settings(
    project_id: str, body: ModelPolicy, models: ModelSettings
) -> dict[str, Any]:
    """Replace the policy (admin and owner). A cloud model needs `allow_external` and a daily budget."""
    return models.update(project_id, body)


@router.get("/usage")
def get_usage(
    project_id: str,
    models: ModelSettings,
    since: Annotated[
        str | None, Query(alias="from", max_length=10, description=DAY)
    ] = None,
    until: Annotated[
        str | None, Query(alias="to", max_length=10, description=DAY)
    ] = None,
) -> dict[str, Any]:
    """Model calls, tokens and cost per day and model (admin, owner and reviewer). Without dates: the last 30 days."""
    return models.usage(project_id, since, until)
