
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from cad_engine.document_manager.manager import DocumentManager
from cad_engine.schemas.operation import (
    AppendPadOperation,
    CreatePocketOperation,
)


class DocumentActionRegistryError(RuntimeError):
    """Raised when a document action cannot be dispatched."""


class DocumentActionRegistry:
    """
    Validates and dispatches actions on existing FreeCAD documents.

    Supported actions:
        - inspect_document
        - append_pad
        - append_pocket
    """

    def __init__(
        self,
        document_manager: DocumentManager | None = None,
    ) -> None:
        self.document_manager = (
            document_manager or DocumentManager()
        )

        self._actions = {
            "inspect_document": self._inspect_document,
            "append_pad": self._append_pad,
            "append_pocket": self._append_pocket,
        }

    def list_actions(self) -> list[str]:
        """Return all registered document actions."""
        return sorted(self._actions.keys())

    def get_handler(self, action_name: str):
        """Return the handler for a registered action."""
        handler = self._actions.get(action_name)

        if handler is None:
            raise DocumentActionRegistryError(
                f"Unsupported document action: {action_name}"
            )

        return handler

    @staticmethod
    def _validate_document_path(
        document_path: str | Path,
    ) -> Path:
        """Validate the supplied document path."""
        if not isinstance(document_path, (str, Path)):
            raise DocumentActionRegistryError(
                "document_path must be a string or Path."
            )

        if not str(document_path).strip():
            raise DocumentActionRegistryError(
                "document_path cannot be empty."
            )

        return Path(document_path).expanduser()

    @staticmethod
    def _validate_operation(
        payload: dict[str, Any] | BaseModel | None,
        schema: type[BaseModel],
    ) -> BaseModel:
        """Validate an action payload using its Pydantic schema."""
        if payload is None:
            raise DocumentActionRegistryError(
                "An operation payload is required for this action."
            )

        if isinstance(payload, BaseModel):
            payload = payload.model_dump()

        if not isinstance(payload, dict):
            raise DocumentActionRegistryError(
                "Operation payload must be a dictionary or Pydantic model."
            )

        return schema.model_validate(payload)

    def execute(
        self,
        action_name: str,
        document_path: str | Path,
        operation: dict[str, Any] | BaseModel | None = None,
    ) -> dict[str, Any]:
        """
        Validate and execute an action on an existing document.

        inspect_document does not require an operation payload.
        append_pad and append_pocket require validated operations.
        """
        handler = self.get_handler(action_name)

        path = self._validate_document_path(document_path)

        return handler(
            document_path=path,
            operation=operation,
        )

    def _inspect_document(
        self,
        document_path: Path,
        operation: Any = None,
    ) -> dict[str, Any]:
        if operation is not None:
            raise DocumentActionRegistryError(
                "inspect_document does not accept an operation payload."
            )

        return self.document_manager.inspect_document(
            document_path
        )

    def _append_pad(
        self,
        document_path: Path,
        operation: dict[str, Any] | BaseModel | None,
    ) -> dict[str, Any]:
        validated_operation = self._validate_operation(
            operation,
            AppendPadOperation,
        )

        return self.document_manager.apply_pad(
            document_path,
            validated_operation,
        )

    def _append_pocket(
        self,
        document_path: Path,
        operation: dict[str, Any] | BaseModel | None,
    ) -> dict[str, Any]:
        validated_operation = self._validate_operation(
            operation,
            CreatePocketOperation,
        )

        return self.document_manager.apply_pocket(
            document_path,
            validated_operation,
        )


# Shared registry instance for application use.
document_action_registry = DocumentActionRegistry()
