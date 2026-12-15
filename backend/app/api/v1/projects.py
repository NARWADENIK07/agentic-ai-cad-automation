"""Projects (F12)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from backend.app.api.deps import DEFAULT_PAGE, Cursor, Limit, Projects
from backend.app.api.v1.schemas import ProjectCreate

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.get("")
def list_projects(
    projects: Projects, limit: Limit = DEFAULT_PAGE, cursor: Cursor = None
) -> dict[str, Any]:
    """Projects of the current actor, paginated."""
    return projects.list(limit, cursor).model_dump()


@router.post("", status_code=201)
def create_project(body: ProjectCreate, projects: Projects) -> dict[str, Any]:
    return projects.create(body.name, body.description)


@router.get("/{project_id}")
def get_project(project_id: str, projects: Projects) -> dict[str, Any]:
    return projects.get(project_id)
