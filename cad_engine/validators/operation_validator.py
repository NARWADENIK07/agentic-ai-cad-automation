
from typing import Annotated, Union, Any

from pydantic import Field, TypeAdapter


from cad_engine.schemas.operation import (
    CreateBoxOperation,
    CreateCylinderOperation,
    CreateSphereOperation,
    CreateConeOperation,
    CreateSketchOperation,
)


CADOperation = Annotated[
    Union[
        CreateBoxOperation,
        CreateCylinderOperation,
        CreateSphereOperation,
        CreateConeOperation,
        CreateSketchOperation,
    ],
    Field(discriminator="operation"),
]

operation_adapter = TypeAdapter(CADOperation)


def validate_operation(payload: dict[str, Any]):
    return operation_adapter.validate_python(payload)
