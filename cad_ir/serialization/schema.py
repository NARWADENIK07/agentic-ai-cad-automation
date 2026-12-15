"""Export the JSON Schema: ``python -m cad_ir.serialization.schema`` writes ``schemas/cad_ir_0.1.json`` and ``cad_ir_0.2.json``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cad_ir.models.assembly import AssemblyIR
from cad_ir.models.ir import CADIR

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "cad_ir_0.1.json"
ASSEMBLY_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "schemas" / "cad_ir_0.2.json"
)


def json_schema() -> dict[str, Any]:
    schema = CADIR.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://agentic-cad-studio.local/schemas/cad_ir_0.1.json"
    return schema


def render() -> str:
    return json.dumps(json_schema(), indent=2, sort_keys=True) + "\n"


def assembly_json_schema() -> dict[str, Any]:
    schema = AssemblyIR.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://agentic-cad-studio.local/schemas/cad_ir_0.2.json"
    return schema


def render_assembly() -> str:
    return json.dumps(assembly_json_schema(), indent=2, sort_keys=True) + "\n"


def main() -> None:
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(render(), encoding="utf-8", newline="\n")
    ASSEMBLY_SCHEMA_PATH.write_text(render_assembly(), encoding="utf-8", newline="\n")
    print(f"wrote {SCHEMA_PATH} and {ASSEMBLY_SCHEMA_PATH}")


if __name__ == "__main__":
    main()
