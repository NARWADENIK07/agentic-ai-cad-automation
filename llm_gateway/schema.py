"""The strict form of a JSON schema for cloud models (F36).

Hosted APIs refuse parts of what Pydantic writes (``minimum``, ``default``, ...) and want every property listed as
required, with null for "not stated". Only the schema that is sent changes: the gateway still checks the answer with
the original Pydantic model, so a limit that is removed here is still enforced there.
"""

from __future__ import annotations

from typing import Any

from common.errors import CADError, ErrorCode

_LIMITS = (
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "uniqueItems",
)
_DROPPED = frozenset({*_LIMITS, "default", "title", "examples"})
_NAMED_CHILDREN = ("properties", "$defs", "definitions")
_MUST_NOT_BE_INVENTED = frozenset({"number", "integer", "boolean"})


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """A strict copy of ``schema``. Raises ``CADError(INTERNAL_ERROR)`` for an optional number that cannot be null."""
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in _DROPPED:
            continue
        if key in _NAMED_CHILDREN and isinstance(value, dict):
            out[key] = {name: strict_schema(child) for name, child in value.items()}
        elif isinstance(value, dict):
            out[key] = strict_schema(value)
        elif isinstance(value, list):
            out[key] = [strict_schema(v) if isinstance(v, dict) else v for v in value]
        else:
            out[key] = value
    limits = [f"{key} {schema[key]:g}" for key in _LIMITS if _is_number(schema, key)]
    if limits:
        words = f"({', '.join(limits)})"
        out["description"] = f"{out.get('description', '')} {words}".strip()
    if schema.get("type") == "object":
        properties = out.setdefault("properties", {})
        for name in set(properties) - set(schema.get("required", [])):
            if schema["properties"][name].get("type") in _MUST_NOT_BE_INVENTED:
                raise CADError(
                    ErrorCode.INTERNAL_ERROR,
                    f"The optional field '{name}' must allow null: a required one makes the model invent a value.",
                )
        out["required"] = list(properties)
        out["additionalProperties"] = False
    return out


def _is_number(schema: dict[str, Any], key: str) -> bool:
    value = schema.get(key)
    return isinstance(value, (int, float)) and not isinstance(value, bool)
