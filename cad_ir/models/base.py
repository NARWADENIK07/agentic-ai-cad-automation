"""Shared model base and identifier types for CAD-IR."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

SCHEMA_VERSION = "0.1"
PART_SCHEMA_VERSION_03 = "0.3"
EXTENSION_PREFIX = "x_"

# Lower-case so an id can be used as a CAD handle and a sketch constraint name unchanged.
Ident = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,55}$")]


class IRModel(BaseModel):
    """Known fields are validated; ``x_*`` extension fields are preserved; anything else is rejected.

    A misspelled or unknown field is never silently dropped (it could be a critical
    one such as a dimension). Producers that need extra optional data name it ``x_...``.
    """

    model_config = ConfigDict(extra="allow", allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def _reject_unknown_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            unknown = sorted(
                str(k)
                for k in data
                if k not in cls.model_fields and not str(k).startswith(EXTENSION_PREFIX)
            )
            if unknown:
                raise ValueError(
                    f"unknown field(s) {unknown}; optional extensions must be named '{EXTENSION_PREFIX}...'"
                )
        return data
