"""Parameter schema for ``add_shell`` (F38, D-095). Lengths are C3 quantities on input and mm after validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cad_engine.schemas.sketch import FaceSelector, Ident, PositiveLength

MAX_OPENINGS = 6


class AddShellParams(BaseModel):
    """``add_shell``: hollow the part out to one wall ``thickness`` and open the faces in ``open_faces``.

    ``direction`` has no default and is always asked for: ``inward`` keeps the outer size, ``outward`` keeps the
    part as the cavity and grows it by the thickness (not at an opening). Every face rule must find exactly one
    face, and all of them a different one.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    feature_id: Ident
    open_faces: list[FaceSelector] = Field(min_length=1, max_length=MAX_OPENINGS)
    thickness: PositiveLength
    direction: Literal["inward", "outward"]


SHELL_PARAMS: dict[str, type[BaseModel]] = {"add_shell": AddShellParams}
