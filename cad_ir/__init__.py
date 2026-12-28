"""CAD-IR v0.1: a CAD-neutral design representation (CONTRACTS C6).

Imports no CAD library and no adapter. The only repo packages it uses are
``common`` and, in the translator, the parameter schemas of ``cad_engine.schemas``.
"""

from cad_ir.models import (
    ASSEMBLY_SCHEMA_VERSION,
    CADIR,
    PART_SCHEMA_VERSION_03,
    SCHEMA_VERSION,
    AssemblyIR,
    PartIR,
)
from cad_ir.serialization.json_io import dumps, loads, parse_cad_ir

__all__ = [
    "PART_SCHEMA_VERSION_03",
    "PartIR",
    "ASSEMBLY_SCHEMA_VERSION",
    "CADIR",
    "SCHEMA_VERSION",
    "AssemblyIR",
    "dumps",
    "loads",
    "parse_cad_ir",
]
