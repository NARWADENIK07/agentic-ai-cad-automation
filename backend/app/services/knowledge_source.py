"""The agent's view of project knowledge (F26): ``KnowledgeSource`` over ``KnowledgeService``, for one actor and project."""

from __future__ import annotations

from typing import Any

from backend.app.core.runtime import ApiRuntime
from backend.app.services.knowledge import KnowledgeService


class ServiceKnowledgeSource:
    def __init__(self, runtime: ApiRuntime, actor: str, project_id: str) -> None:
        self._service, self._project_id = KnowledgeService(runtime, actor), project_id

    def passages(self, query: str, k: int) -> list[dict[str, Any]]:
        return self._service.hints(self._project_id, query, k)

    def search(self, query: str, k: int) -> list[dict[str, Any]] | None:
        return self._service.for_question(self._project_id, query, k)
