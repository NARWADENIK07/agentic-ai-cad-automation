"""The answer format of the model (section B3 of ``F39_text-to-cad-v2.md``).

It has no field for a source, a confirmation, a calculated coordinate or an operation: only code decides those.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

MAX_FEATURES = 200
MAX_ITEMS = 500
FeatureType = Literal[
    "block", "disc", "section", "angle", "boss", "hole", "hole_circle", "corner_holes", "keyway", "shell", "fillet",
    "chamfer",
]  # fmt: skip


def _plain(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class DraftFeature(_Strict):
    id: str = Field(max_length=64)
    type: Annotated[FeatureType, BeforeValidator(_plain)]


class DraftValue(_Strict):
    """A number of the request. ``quote``: its exact words."""

    feature: str = Field(max_length=64)
    key: str = Field(max_length=64)
    number: float | None
    unit: str | None
    quote: str | None


class DraftChoice(_Strict):
    """A word of the request, such as "top" or "outside". ``quote``: its exact words."""

    feature: str = Field(max_length=64)
    key: str = Field(max_length=64)
    choice: str = Field(max_length=64)
    quote: str | None


class PartDraft(_Strict):
    """``features`` in building order. ``not_expressible``: quotes that this format cannot say."""

    features: list[DraftFeature] = Field(max_length=MAX_FEATURES)
    values: list[DraftValue] = Field(max_length=MAX_ITEMS)
    choices: list[DraftChoice] = Field(max_length=MAX_ITEMS)
    not_expressible: list[str] = Field(max_length=MAX_ITEMS)
