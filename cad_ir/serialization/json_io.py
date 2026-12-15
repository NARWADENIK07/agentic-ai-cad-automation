"""Read and write CAD-IR as JSON. Invalid input becomes ``CADError(CAD_IR_INVALID)``."""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from cad_ir.models.assembly import ASSEMBLY_SCHEMA_VERSION, AssemblyIR
from cad_ir.models.ir import CADIR
from common.errors import CADError, ErrorCode


def parse_cad_ir(data: Any) -> CADIR | AssemblyIR:
    """Validate a dict into a ``CADIR`` (schema 0.1, a part) or an ``AssemblyIR`` (0.2, an assembly).

    Raises:
        CADError: ``CAD_IR_INVALID`` with ``details.problems`` (path and reason per problem;
            no input values are echoed).
    """
    model = (
        AssemblyIR
        if isinstance(data, dict)
        and data.get("schema_version") == ASSEMBLY_SCHEMA_VERSION
        else CADIR
    )
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        problems = [
            {
                "path": ".".join(str(p) for p in e["loc"]),
                "reason": e["msg"].removeprefix("Value error, "),
            }
            for e in exc.errors()
        ]
        raise CADError(
            ErrorCode.CAD_IR_INVALID,
            "The CAD-IR is not valid.",
            details={"problems": problems},
        ) from exc


def loads(text: str | bytes) -> CADIR | AssemblyIR:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise CADError(
            ErrorCode.CAD_IR_INVALID, "The CAD-IR is not valid JSON."
        ) from exc
    return parse_cad_ir(data)


def dumps(ir: CADIR | AssemblyIR, *, indent: int | None = 2) -> str:
    """Stable JSON: declared field order, ``x_`` extensions kept."""
    return json.dumps(ir.model_dump(mode="json"), indent=indent, ensure_ascii=False)
