
from typing import Annotated, Any, Union

from pydantic import Field, TypeAdapter

from cad_engine.schemas.operation import (
    CreateBoxOperation,
    CreateCylinderOperation,
    CreateSphereOperation,
    CreateConeOperation,
    CreateSketchOperation,
    CreatePadOperation,
    CreatePocketOperation,
)


# All operations that create a new CAD document.
CADOperation = Annotated[
    Union[
        CreateBoxOperation,
        CreateCylinderOperation,
        CreateSphereOperation,
        CreateConeOperation,
        CreateSketchOperation,
        CreatePadOperation,
        CreatePocketOperation,
    ],
    Field(discriminator="operation"),
]


operation_adapter = TypeAdapter(CADOperation)


def validate_operation(payload: dict[str, Any]) -> CADOperation:
    """Validate a dictionary and return its typed CAD operation."""
    return operation_adapter.validate_python(payload)
