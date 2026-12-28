"""Export the JSON Schema: ``python -m cad_ir.serialization.schema`` writes ``schemas/cad_ir_0.1.json``, ``0.2`` and ``0.3``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cad_ir.models.assembly import AssemblyIR
from cad_ir.models.ir import CADIR
from cad_ir.models.part import PartIR

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "cad_ir_0.1.json"
ASSEMBLY_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "schemas" / "cad_ir_0.2.json"
)

PART_SCHEMA_PATH_03 = (
    Path(__file__).resolve().parents[2] / "schemas" / "cad_ir_0.3.json"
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


def part_json_schema_03() -> dict[str, Any]:
    schema = PartIR.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://agentic-cad-studio.local/schemas/cad_ir_0.3.json"
    return schema


def render_part_03() -> str:
    return json.dumps(part_json_schema_03(), indent=2, sort_keys=True) + "\n"


def main() -> None:
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(render(), encoding="utf-8", newline="\n")
    ASSEMBLY_SCHEMA_PATH.write_text(render_assembly(), encoding="utf-8", newline="\n")
    PART_SCHEMA_PATH_03.write_text(render_part_03(), encoding="utf-8", newline="\n")
    print(f"wrote {SCHEMA_PATH}, {ASSEMBLY_SCHEMA_PATH} and {PART_SCHEMA_PATH_03}")


if __name__ == "__main__":
    main()
