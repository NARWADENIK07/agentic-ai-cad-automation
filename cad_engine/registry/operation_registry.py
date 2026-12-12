
from typing import Any, Callable

from pydantic import BaseModel

from cad_engine.executor.cad_executor import CADExecutor
from cad_engine.validators.operation_validator import validate_operation

from cad_engine.operations.create_box import create_box
from cad_engine.operations.create_cylinder import create_cylinder
from cad_engine.operations.create_sphere import create_sphere
from cad_engine.operations.create_cone import create_cone
from cad_engine.operations.create_sketch import create_sketch
from cad_engine.operations.create_pad import create_pad
from cad_engine.operations.create_pocket import create_pocket


OperationHandler = Callable[..., dict[str, Any]]


class OperationRegistryError(RuntimeError):
    """Raised when an operation cannot be dispatched."""


class OperationRegistry:
    """Validates and dispatches supported CAD creation operations."""

    def __init__(self) -> None:
        self._handlers: dict[str, OperationHandler] = {
            "create_box": create_box,
            "create_cylinder": create_cylinder,
            "create_sphere": create_sphere,
            "create_cone": create_cone,
            "create_sketch": create_sketch,
            "create_pad": create_pad,
            "create_pocket": create_pocket,
        }

    def list_operations(self) -> list[str]:
        """Return the registered operation names."""
        return sorted(self._handlers.keys())

    def get_handler(self, operation_name: str) -> OperationHandler:
        """Return a handler for a registered operation."""
        handler = self._handlers.get(operation_name)

        if handler is None:
            raise OperationRegistryError(
                f"Unsupported CAD operation: {operation_name}"
            )

        return handler

    def execute(
        self,
        payload: dict[str, Any] | BaseModel,
        executor: CADExecutor | None = None,
        output_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Validate and execute a CAD creation operation.

        The operation handler remains responsible for creating
        the FreeCAD document and validating its result.
        """

        if isinstance(payload, BaseModel):
            operation = validate_operation(payload.model_dump())
        else:
            operation = validate_operation(payload)

        operation_name = getattr(operation, "operation", None)

        if not isinstance(operation_name, str):
            raise OperationRegistryError(
                "The supplied object does not contain a valid operation name."
            )

        handler = self.get_handler(operation_name)

        if output_name is None:
            return handler(
                operation=operation,
                executor=executor,
            )

        return handler(
            operation=operation,
            executor=executor,
            output_name=output_name,
        )


# Shared registry instance for application use.
operation_registry = OperationRegistry()
