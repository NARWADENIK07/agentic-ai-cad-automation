"""Saved workflows (F27, ADR D-038, CONTRACTS C21): create, edit, import, export, dry run, macro.

A workflow is validated data. This service never runs code: a run is an ordinary plan that goes through the
agent's approval policy (see ``workflow_runs.py``). Authorization comes first in every method.
"""

from __future__ import annotations

import json
import re
from typing import Any

from agent_core.execution import ExecutionDeps
from agent_core.graph import AgentDeps
from agent_core.graph.nodes.planning import make_capability_check
from agent_core.planning.plan import ExecutionPlan, plan_hash
from agent_core.policy import decide_policy
from automation_engine import macro_export
from automation_engine.workflows import (
    Replacement,
    WorkflowDefinition,
    WorkflowParameter,
    content_hash,
    export_workflow,
    import_workflow,
    instantiate,
    parse_workflow,
    workflow_from_plan,
)
from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.database.base import utc_now
from backend.app.database.models import WorkflowRow
from backend.app.repositories.base import Scope
from backend.app.repositories.runs import AuditRepository
from backend.app.repositories.workflows import WorkflowRepository
from backend.app.services import idempotency
from backend.app.services.model_access import gateway_for
from backend.app.services.agent_graph import build_execution_deps
from backend.app.services.agent_requests import AgentRequestService
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id, parse_id
from common.logging import redact
from storage.revisions.paths import check_name

_SLUG = re.compile(r"[^A-Za-z0-9_-]+")


def workflow_view(row: WorkflowRow, *, full: bool = True) -> dict[str, Any]:
    definition = row.definition
    view: dict[str, Any] = {
        "id": row.id,
        "project_id": row.project_id,
        "version": row.version,
        "name": row.name,
        "origin": row.origin,
        "content_hash": row.content_hash,
        "source_request_id": row.source_request_id,
        "created_by": row.created_by,
        "created_at": row.created_at,
        "description": definition.get("description", ""),
        "parameters": definition.get("parameters", []),
        "step_count": len(definition.get("steps", [])),
        "operations": [s["operation"] for s in definition.get("steps", [])],
        "limitations": definition.get("limitations", []),
    }
    if full:
        view["definition"] = definition
    return view


def default_document_name(workflow_name: str) -> str:
    base = _SLUG.sub("_", workflow_name).strip("_")[:60] or "part"
    return (
        f"{base}_{new_id(IdPrefix.DOCUMENT).removeprefix(IdPrefix.DOCUMENT.value)[:6]}"
    )


class WorkflowService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    # ---- helpers --------------------------------------------------------------------
    def _audit(self, scope: Scope, kind: str, **data: Any) -> None:
        with self.runtime.session_factory.begin() as session:
            AuditRepository(session, scope).add(
                new_id(IdPrefix.AUDIT), "", kind, self.actor, redact(data), utc_now()
            )

    def _definition(
        self, scope: Scope, workflow_id: str, version: int | None = None
    ) -> tuple[WorkflowRow, WorkflowDefinition]:
        parse_id(workflow_id, IdPrefix.WORKFLOW)
        with self.runtime.session_factory() as session:
            repo = WorkflowRepository(session, scope)
            row = (
                repo.version(workflow_id, version)
                if version is not None
                else repo.current(workflow_id)
            )
            session.expunge(row)
        return row, parse_workflow(
            row.definition
        )  # a stored definition is checked again before every use

    def _save(
        self,
        scope: Scope,
        defn: WorkflowDefinition,
        *,
        origin: str,
        workflow_id: str | None = None,
        version: int = 1,
        source_request_id: str | None = None,
    ) -> dict[str, Any]:
        wid = workflow_id or new_id(IdPrefix.WORKFLOW)
        with self.runtime.session_factory.begin() as session:
            row = WorkflowRepository(session, scope)._add(
                id=wid,
                version=version,
                name=defn.name,
                origin=origin,
                definition=defn.model_dump(mode="json"),
                content_hash=content_hash(defn),
                source_request_id=source_request_id,
                created_by=self.actor,
            )
            return workflow_view(row)

    # ---- create, read, edit -----------------------------------------------------------
    def create(
        self, project_id: str, body: dict[str, Any], idempotency_key: str | None = None
    ) -> tuple[dict[str, Any], bool]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_WRITE)

        def create() -> tuple[str, dict[str, Any]]:
            if (body.get("definition") is None) == (
                body.get("from_request_id") is None
            ):
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS,
                    "Give either a definition or a request to start from.",
                    details={"parameters": ["definition", "from_request_id"]},
                )
            if body.get("definition") is not None:
                defn, origin, source = (
                    parse_workflow(body["definition"]),
                    "created",
                    None,
                )
            else:
                defn, source = (
                    self._from_request(project_id, body),
                    body["from_request_id"],
                )
                origin = "from_request"
            view = self._save(scope, defn, origin=origin, source_request_id=source)
            self._audit(
                scope,
                "workflow_created",
                workflow_id=view["id"],
                origin=origin,
                content_hash=view["content_hash"],
            )
            return view["id"], view

        return idempotency.run_once(
            self.runtime.session_factory,
            project_id,
            "workflow",
            idempotency_key,
            body,
            create,
        )

    def _from_request(
        self, project_id: str, body: dict[str, Any]
    ) -> WorkflowDefinition:
        requests = AgentRequestService(self.runtime, self.actor)
        shown = requests.plan(project_id, body["from_request_id"])
        if shown["status"] != "completed":
            raise CADError(
                ErrorCode.CONFLICT,
                "A workflow can only be made from a request that finished successfully.",
                details={"status": shown["status"]},
            )
        plan = ExecutionPlan.model_validate(shown["plan"])
        try:
            parameters = [
                WorkflowParameter.model_validate(p) for p in body.get("parameters", [])
            ]
            replacements = [
                Replacement.model_validate(r) for r in body.get("replacements", [])
            ]
        except ValueError as exc:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "The parameters or replacements are not valid.",
                details={"reason": type(exc).__name__},
            ) from exc
        return workflow_from_plan(
            plan,
            name=body.get("name") or plan.document_name,
            description=body.get("description", ""),
            parameters=parameters,
            replacements=replacements,
            original_values={
                k: float(v) for k, v in (body.get("original_values") or {}).items()
            },
        )

    def list(
        self, project_id: str, limit: int, cursor: str | None
    ) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_READ)
        with self.runtime.session_factory() as session:
            return paginate(
                [
                    workflow_view(r, full=False)
                    for r in WorkflowRepository(session, scope).latest_of_each()
                ],
                lambda v: v["id"],
                limit,
                cursor,
            )

    def get(
        self, project_id: str, workflow_id: str, version: int | None = None
    ) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_READ)
        parse_id(workflow_id, IdPrefix.WORKFLOW)
        with self.runtime.session_factory() as session:
            repo = WorkflowRepository(session, scope)
            row = (
                repo.version(workflow_id, version)
                if version is not None
                else repo.current(workflow_id)
            )
            view = workflow_view(row)
            view["versions"] = [h.version for h in repo.history(workflow_id)]
            return view

    def update(
        self,
        project_id: str,
        workflow_id: str,
        definition: dict[str, Any],
        if_match: str | None,
    ) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_WRITE)
        row, _ = self._definition(scope, workflow_id)
        if if_match is None or if_match.strip('"') != row.content_hash:
            raise CADError(
                ErrorCode.CONFLICT,
                "The workflow changed since you read it; read it again.",
                details={"content_hash": row.content_hash},
            )
        defn = parse_workflow(definition)
        if content_hash(defn) == row.content_hash:
            return self.get(project_id, workflow_id)
        view = self._save(
            scope,
            defn,
            origin=row.origin,
            workflow_id=workflow_id,
            version=row.version + 1,
            source_request_id=row.source_request_id,
        )
        self._audit(
            scope,
            "workflow_edited",
            workflow_id=workflow_id,
            version=view["version"],
            content_hash=view["content_hash"],
        )
        return view

    def delete(self, project_id: str, workflow_id: str) -> None:
        scope = self.projects.scope(project_id, Action.WORKFLOW_WRITE)
        parse_id(workflow_id, IdPrefix.WORKFLOW)
        with self.runtime.session_factory.begin() as session:
            WorkflowRepository(session, scope).delete_all_versions(workflow_id)
        self._audit(scope, "workflow_deleted", workflow_id=workflow_id)

    # ---- import and export --------------------------------------------------------------
    def import_file(self, project_id: str, raw: bytes) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_WRITE)
        defn = import_workflow(
            raw
        )  # CADError and nothing stored when the file is not acceptable
        view = self._save(scope, defn, origin="imported")
        self._audit(
            scope,
            "workflow_imported",
            workflow_id=view["id"],
            content_hash=view["content_hash"],
        )
        return view

    def export_file(
        self, project_id: str, workflow_id: str, version: int | None = None
    ) -> tuple[str, str]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_READ)
        _, defn = self._definition(scope, workflow_id, version)
        text = export_workflow(
            defn
        )  # the file's hash is of the exported form, which has no request id
        return text, json.loads(text)["content_hash"]

    # ---- dry run and macro --------------------------------------------------------------
    def plan_for(
        self,
        scope: Scope,
        workflow_id: str,
        values: dict[str, Any],
        document_name: str | None,
        version: int | None = None,
    ) -> tuple[WorkflowRow, WorkflowDefinition, ExecutionPlan]:
        row, defn = self._definition(scope, workflow_id, version)
        name = check_name(document_name or default_document_name(defn.name), "document")
        plan = instantiate(
            defn, values, request_id=new_id(IdPrefix.REQUEST), document_name=name
        )
        return row, defn, plan

    def dry_run(
        self,
        project_id: str,
        workflow_id: str,
        values: dict[str, Any],
        adapter_id: str | None,
        document_name: str | None,
        version: int | None = None,
    ) -> dict[str, Any]:
        """Resolve the values, build the plan and say whether it could run and whether it needs approval.
        No document is written. The adapter is asked what it supports, nothing else."""
        scope = self.projects.scope(project_id, Action.WORKFLOW_RUN)
        row, _, plan = self.plan_for(scope, workflow_id, values, document_name, version)
        adapter = adapter_id or self.runtime.default_adapter
        execution: ExecutionDeps = build_execution_deps(
            self.runtime, scope, adapter, connect=True
        )
        deps = AgentDeps(gateway=gateway_for(self.runtime, scope), execution=execution)
        checked = make_capability_check(deps)(
            {"execution_plan": plan.model_dump(mode="json")}
        )
        policy = decide_policy(plan, auto_run_low_risk=execution.auto_run_low_risk)
        error = checked.get("error")
        return {
            "workflow_id": row.id,
            "version": row.version,
            "adapter_id": adapter,
            "plan": plan.model_dump(mode="json"),
            "plan_hash": plan_hash(plan),
            "policy": policy.model_dump(mode="json"),
            "can_run": error is None,
            "problem": None
            if error is None
            else {k: error.get(k) for k in ("code", "message", "details")},
        }

    def macro(
        self,
        project_id: str,
        workflow_id: str,
        values: dict[str, Any],
        document_name: str | None,
        version: int | None = None,
    ) -> tuple[str, str]:
        scope = self.projects.scope(project_id, Action.WORKFLOW_READ)
        _, defn = self._definition(scope, workflow_id, version)
        name = check_name(document_name or default_document_name(defn.name), "document")
        text = macro_export.render_macro(defn, values, document_name=name)
        self._audit(
            scope,
            "workflow_macro_exported",
            workflow_id=workflow_id,
            content_hash=content_hash(defn),
        )
        return text, name
