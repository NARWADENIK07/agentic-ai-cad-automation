"""One operation on a document: check the request, open the source, apply and save. Used by single calls and batches."""

import os

from .common import (
    DEFAULT_LINEAR_TOL_MM,
    DEFAULT_VOLUME_REL_TOL,
    PROTOCOL_VERSION,
    _Failure,
    _within,
)
from .documents import _open_document, _wait_for_techdraw, _written_files
from .drawing_sections import _forget_step
from .registry import (
    MODEL_HANDLERS,
    _NEW_DOCUMENT_OPERATIONS,
    _READ_ONLY_MODEL_OPERATIONS,
)


def _check_modeling(request):
    """Refuse a request that names a wrong path; return the source document (or None) and the context."""
    operation = request["operation"]
    workspace = request["workspace_root"]
    read_only = operation in _READ_ONLY_MODEL_OPERATIONS
    source = request.get("source_document_path")
    document_path = request["document_path"]
    if read_only:
        source = source or document_path
    if source is not None and not (
        _within(workspace, source) and os.path.isfile(source)
    ):
        raise _Failure(
            "DOCUMENT_NOT_FOUND", "The source document does not exist in the workspace."
        )
    if operation not in _NEW_DOCUMENT_OPERATIONS and source is None:
        raise _Failure(
            "MISSING_REQUIRED_PARAMETER", "This operation needs a source document."
        )
    if not read_only:
        if not _within(workspace, document_path):
            raise _Failure(
                "INVALID_PARAMETERS", "Document path is outside the workspace."
            )
        if os.path.exists(document_path):
            raise _Failure(
                "CONFLICT", "Document already exists; it is never overwritten."
            )
    tol = request.get("tolerances") or {}
    ctx = {
        "warnings": [],
        "workspace": workspace,
        "linear_tol": float(tol.get("linear_mm", DEFAULT_LINEAR_TOL_MM)),
        "volume_rel": float(tol.get("volume_relative", DEFAULT_VOLUME_REL_TOL)),
    }
    return source, ctx


def _start_modeling(App, source):
    return _open_document(App, source) if source else App.newDocument("Part")


def _apply_modeling(App, doc, request, ctx):
    """One step: ``_apply_and_save`` with no box or section half kept from another step (D-097)."""
    _forget_step()
    try:
        return _apply_and_save(App, doc, request, ctx)
    finally:
        _forget_step()  # also when the step fails


def _apply_and_save(App, doc, request, ctx):
    """Run the handler on ``doc``, save it as the new document (unless it is read-only) and return the response."""
    operation = request["operation"]
    document_path = request["document_path"]
    data = MODEL_HANDLERS[operation](App, doc, request["params"], ctx)
    _wait_for_techdraw(doc)
    if operation not in _READ_ONLY_MODEL_OPERATIONS:
        os.makedirs(os.path.dirname(document_path), exist_ok=True)
        _written_files.append(document_path)
        doc.saveAs(document_path)
        data["file"] = document_path
        data["object_count"] = len(doc.Objects)
    data["operation"] = operation
    return {
        "protocol_version": PROTOCOL_VERSION,
        "ok": True,
        "data": data,
        "error": None,
        "warnings": ctx["warnings"],
        "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
    }
