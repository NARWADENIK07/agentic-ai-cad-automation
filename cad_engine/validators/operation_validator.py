
from cad_engine.schemas.operation import CreateBoxOperation


def validate_operation(
    payload: dict,
) -> CreateBoxOperation:
    """
    Validate an incoming CAD operation request.

    Returns a validated operation model.
    Raises Pydantic ValidationError for invalid input.
    """

    return CreateBoxOperation.model_validate(payload)
