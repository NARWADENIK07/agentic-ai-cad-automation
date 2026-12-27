"""Promote the validated document to a revision and export copies (F10).

Rules: nothing is promoted unless validation passed or warned (never a failure,
never an override). A new document is imported as revision 1 of its name; an
existing document is never overwritten (``CONFLICT``). The native file comes from
``adapter.export_document``; an adapter that produces no real file (the mock) gets
no revision, and the report says so. STEP is exported only when the adapter's
capability report lists it.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from agent_core.execution.deps import ExecutionDeps
from agent_core.planning.plan import ExecutionPlan
from agent_core.execution.runner import final_document
from cad_adapters.base import CADAdapter, CapabilityReport, DocumentRef, ExportRequest
from common.errors import CADError
from common.ids import IdPrefix, new_id
from storage.revisions.store import sha256_of


def _file_of(data: dict[str, Any] | None) -> Path | None:
    raw = (data or {}).get("file")
    if not isinstance(raw, str) or "://" in raw:
        return None
    path = Path(raw)
    return path if path.is_file() else None


def _artifact(kind: str, path: Path, **extra: Any) -> dict[str, Any]:
    return {
        "artifact_id": new_id(IdPrefix.ARTIFACT),
        "kind": kind,
        "path": path.as_posix(),
        "sha256": sha256_of(path),
        "size_bytes": path.stat().st_size,
        **extra,
    }


def revision_title(document: str, number: int) -> str:
    """What a CAD window calls a saved revision: ``mounting_plate r0002``."""
    return f"{document} r{number:04d}"


def native_artifact(stored: Path, revision_id: str) -> dict[str, Any]:
    """The record of the stored revision file."""
    return _artifact("native_revision", stored, revision_id=revision_id, format="FCStd")


def preview_artifact(
    adapter: CADAdapter,
    capabilities: CapabilityReport,
    document: DocumentRef,
    target: Path,
    source: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Export the preview mesh of ``document`` to ``target``: ``(artifact, None)`` or ``(None, note for the user)``.

    ``source`` is the native artifact the mesh belongs to.
    """
    if not capabilities.features.get("preview_mesh"):
        return None, "No 3D preview: this adapter does not report preview meshes."
    preview = adapter.export_document(
        ExportRequest(document=document, target_format="GLB")
    )
    preview_file = _file_of(preview.data) if preview.ok else None
    if preview_file is None:
        reason = preview.error.message if preview.error else "no file was written."
        return None, f"No 3D preview: {reason}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(preview_file, target)
    data = preview.data or {}
    return _artifact(
        "preview_mesh",
        target,
        format="GLB",
        units="mm",
        up_axis="Z",
        revision_id=source["revision_id"] if source else None,
        source_artifact_id=source["artifact_id"] if source else None,
        triangle_count=data.get("triangle_count"),
        bounds_mm=data.get("bounds_mm"),
    ), None


def create_artifacts(
    deps: ExecutionDeps,
    plan: ExecutionPlan,
    project: str,
    validation: dict[str, Any],
    capabilities: CapabilityReport,
    operation_ids: list[str],
) -> tuple[
    list[dict[str, Any]], dict[str, Any] | None, list[str], dict[str, Any] | None
]:
    """Return ``(artifacts, revision, notes, error)``.

    ``notes`` are limitations to show the user (a missing export, no native file).
    ``error`` is set when the revision could not be saved (the run is then ``failed``).
    """
    if validation.get("status") not in ("pass", "warn"):
        return (
            [],
            None,
            ["No revision was saved because validation did not pass."],
            None,
        )
    document = DocumentRef(name=final_document(plan))
    artifacts: list[dict[str, Any]] = []
    notes: list[str] = []
    revision: dict[str, Any] | None = None

    native = deps.adapter.export_document(
        ExportRequest(document=document, target_format="FCStd")
    )
    native_file = _file_of(native.data) if native.ok else None
    if native_file is None:
        notes.append(
            "The adapter produced no native file, so no revision was saved (simulated or export unsupported)."
        )
    else:
        try:
            record = deps.store.init_document(
                project,
                plan.document_name,
                native_file,
                actor=deps.actor,
                validation_report=validation,
                # The live window names the adapter that later opens the document (F57); others are their own.
                adapter_id=getattr(
                    deps.adapter, "document_adapter_id", capabilities.adapter_id
                ),
                adapter_version=getattr(
                    deps.adapter,
                    "document_adapter_version",
                    capabilities.adapter_version,
                ),
                operation_ids=operation_ids,
            )
        except CADError as exc:
            return (
                [],
                None,
                notes,
                {
                    "code": exc.code.value,
                    "message": exc.message,
                    "retryable": False,
                    "details": exc.details,
                },
            )
        revision = record.model_dump(mode="json")
        stored = deps.store.revision_path(
            project, plan.document_name, record.revision_id
        )
        artifacts.append(native_artifact(stored, record.revision_id))

    if "STEP" in capabilities.formats.get("export", []):
        step = deps.adapter.export_document(
            ExportRequest(document=document, target_format="STEP")
        )
        step_file = _file_of(step.data) if step.ok else None
        if step_file is None:
            notes.append(
                "STEP export failed"
                + (f": {step.error.message}" if step.error else ".")
            )
        else:
            target = (
                deps.artifacts_dir
                / project
                / plan.document_name
                / f"{plan.document_name}.step"
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(step_file, target)
            artifacts.append(
                _artifact(
                    "step",
                    target,
                    format="STEP",
                    revision_id=revision["revision_id"] if revision else None,
                )
            )
    else:
        notes.append("STEP was not exported: this adapter does not report STEP export.")

    source = next((a for a in artifacts if a["kind"] == "native_revision"), None)
    preview, note = preview_artifact(
        deps.adapter,
        capabilities,
        document,
        deps.artifacts_dir / project / plan.document_name / f"{plan.document_name}.glb",
        source,
    )
    if preview is not None:
        artifacts.append(preview)
    if note is not None:
        notes.append(note)
    named = getattr(deps.adapter, "document_saved", None)
    if revision and named is not None:  # a window names its tab after the revision
        named(
            document.name,
            revision["revision_id"],
            revision_title(plan.document_name, revision["number"]),
        )
    return artifacts, revision, notes, None


__all__ = [
    "create_artifacts",
    "native_artifact",
    "preview_artifact",
    "revision_title",
]
