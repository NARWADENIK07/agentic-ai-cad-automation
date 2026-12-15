from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.api.deps import legacy_guard

from cad_engine.service import cad_service
from cad_engine.service.cad_service import CADServiceError
from cad_engine.validators.operation_validator import CADOperation
from cad_engine.schemas.operation import (
    AppendPadOperation,
    CreatePocketOperation,
)


router = APIRouter()


@router.get("/health", tags=["System"])
def health_check():
    """Check whether the API is running."""

    return {
        "status": "ok",
        "service": "agentic-ai-cad-automation",
    }


@router.get(
    "/operations", tags=["CAD Operations"], dependencies=[Depends(legacy_guard)]
)
def get_operations():
    """Return all supported CAD creation operations."""

    return {
        "operations": cad_service.list_operations(),
    }


@router.get(
    "/document-actions", tags=["Document Actions"], dependencies=[Depends(legacy_guard)]
)
def get_document_actions():
    """Return all supported document actions."""

    return {
        "document_actions": cad_service.list_document_actions(),
    }


@router.get(
    "/documents", tags=["Document Actions"], dependencies=[Depends(legacy_guard)]
)
def get_documents() -> dict[str, Any]:
    """Return the generated CAD documents."""

    try:
        documents = cad_service.list_documents()

        return {
            "success": True,
            "count": len(documents),
            "documents": documents,
        }

    except CADServiceError as exc:
        raise HTTPException(
            status_code=500,
            detail="Failed to list CAD documents. Check the backend error logs.",
        ) from exc


@router.post("/models", tags=["CAD Operations"], dependencies=[Depends(legacy_guard)])
def create_model(
    operation: CADOperation,
    output_name: str | None = Query(
        default=None,
        description="Optional output filename, for example my_box.FCStd",
    ),
) -> dict[str, Any]:
    """Validate and create a new CAD model."""

    try:
        result = cad_service.create_model(
            payload=operation,
            output_name=output_name,
        )

        return result

    except CADServiceError as exc:
        raise HTTPException(
            status_code=500,
            detail="CAD model creation failed. Check the backend error logs.",
        ) from exc


@router.get(
    "/documents/inspect",
    tags=["Document Actions"],
    dependencies=[Depends(legacy_guard)],
)
def inspect_document(
    document_path: str = Query(
        ...,
        description="Absolute path to an existing FreeCAD .FCStd document.",
    ),
) -> dict[str, Any]:
    """Inspect an existing FreeCAD document."""

    try:
        result = cad_service.inspect_document(document_path=document_path)

        return result

    except CADServiceError as exc:
        # Map known input errors to appropriate HTTP responses.
        cause = exc.__cause__

        if isinstance(cause, FileNotFoundError):
            raise HTTPException(
                status_code=404,
                detail="FreeCAD document not found.",
            ) from exc

        if isinstance(cause, ValueError):
            raise HTTPException(
                status_code=400,
                detail=str(cause),
            ) from exc

        raise HTTPException(
            status_code=500,
            detail="Document inspection failed. Check the backend error logs.",
        ) from exc


@router.post(
    "/documents/pad", tags=["Document Actions"], dependencies=[Depends(legacy_guard)]
)
def append_pad(
    document_path: str = Query(
        ...,
        description="Absolute path to an existing FreeCAD .FCStd document.",
    ),
    operation: AppendPadOperation = ...,
) -> dict[str, Any]:
    """Append a Pad feature to an existing FreeCAD document."""

    try:
        return cad_service.append_pad(
            document_path=document_path,
            operation=operation,
        )

    except CADServiceError as exc:
        cause = exc.__cause__

        if isinstance(cause, FileNotFoundError):
            raise HTTPException(
                status_code=404,
                detail="FreeCAD document not found.",
            ) from exc

        if isinstance(cause, ValueError):
            raise HTTPException(
                status_code=400,
                detail=str(cause),
            ) from exc

        raise HTTPException(
            status_code=500,
            detail="Pad operation failed. Check the backend error logs.",
        ) from exc


@router.post(
    "/documents/pocket", tags=["Document Actions"], dependencies=[Depends(legacy_guard)]
)
def append_pocket(
    document_path: str = Query(
        ...,
        description="Absolute path to an existing FreeCAD .FCStd document.",
    ),
    operation: CreatePocketOperation = ...,
) -> dict[str, Any]:
    """Append a Pocket feature to an existing FreeCAD document."""

    try:
        return cad_service.append_pocket(
            document_path=document_path,
            operation=operation,
        )

    except CADServiceError as exc:
        cause = exc.__cause__

        if isinstance(cause, FileNotFoundError):
            raise HTTPException(
                status_code=404,
                detail="FreeCAD document not found.",
            ) from exc

        if isinstance(cause, ValueError):
            raise HTTPException(
                status_code=400,
                detail=str(cause),
            ) from exc

        raise HTTPException(
            status_code=500,
            detail="Pocket operation failed. Check the backend error logs.",
        ) from exc
