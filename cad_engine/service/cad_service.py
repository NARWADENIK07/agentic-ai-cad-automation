
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from cad_engine.executor.cad_executor import CADExecutor
from cad_engine.document_manager.manager import DocumentManager

from cad_engine.registry.operation_registry import (
    OperationRegistry,
    operation_registry,
)

from cad_engine.registry.document_action_registry import (
    DocumentActionRegistry,
    document_action_registry,
)


class CADServiceError(RuntimeError):
    """Raised when a CAD service operation fails."""


class CADService:
    """
    Unified service layer for CAD creation and document actions.

    Coordinates:
        - OperationRegistry
        - DocumentActionRegistry

    Does not execute FreeCAD macros directly.
    """

    def __init__(
        self,
        creation_registry: OperationRegistry | None = None,
        document_registry: DocumentActionRegistry | None = None,
        document_manager: DocumentManager | None = None,
    ) -> None:

        self.creation_registry = (
            creation_registry or operation_registry
        )

        self.document_registry = (
            document_registry or document_action_registry
        )

        self.document_manager = (
            document_manager or DocumentManager()
        )

    def create_model(
        self,
        payload: dict[str, Any] | BaseModel,
        executor: CADExecutor | None = None,
        output_name: str | None = None,
    ) -> dict[str, Any]:
        """Create a new CAD model."""

        try:
            return self.creation_registry.execute(
                payload=payload,
                executor=executor,
                output_name=output_name,
            )

        except Exception as exc:
            raise CADServiceError(
                f"Failed to create CAD model: {exc}"
            ) from exc

    def inspect_document(
        self,
        document_path: str | Path,
    ) -> dict[str, Any]:
        """Inspect an existing FreeCAD document."""

        return self._execute_document_action(
            action_name="inspect_document",
            document_path=document_path,
        )

    def append_pad(
        self,
        document_path: str | Path,
        operation: dict[str, Any] | BaseModel,
    ) -> dict[str, Any]:
        """Append a Pad feature to an existing document."""

        return self._execute_document_action(
            action_name="append_pad",
            document_path=document_path,
            operation=operation,
        )

    def append_pocket(
        self,
        document_path: str | Path,
        operation: dict[str, Any] | BaseModel,
    ) -> dict[str, Any]:
        """Append a Pocket feature to an existing document."""

        return self._execute_document_action(
            action_name="append_pocket",
            document_path=document_path,
            operation=operation,
        )

    def list_operations(self) -> list[str]:
        """List available CAD creation operations."""

        return self.creation_registry.list_operations()

    def list_document_actions(self) -> list[str]:
        """List available existing-document actions."""

        return self.document_registry.list_actions()

    def list_documents(self) -> list[dict[str, Any]]:
        """List generated CAD documents."""

        try:
            return self.document_manager.list_documents()

        except Exception as exc:
            raise CADServiceError(
                f"Failed to list CAD documents: {exc}"
            ) from exc

    def _execute_document_action(
        self,
        action_name: str,
        document_path: str | Path,
        operation: dict[str, Any] | BaseModel | None = None,
    ) -> dict[str, Any]:
        """Execute a registered action on an existing document."""

        try:
            return self.document_registry.execute(
                action_name=action_name,
                document_path=document_path,
                operation=operation,
            )

        except Exception as exc:
            raise CADServiceError(
                f"Failed to execute '{action_name}': {exc}"
            ) from exc


# Shared service instance for application use.
cad_service = CADService()
