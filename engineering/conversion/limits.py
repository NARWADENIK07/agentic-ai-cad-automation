"""What each interchange format keeps and loses (F22). The one place the wording lives.

Everything user-facing about conversion (API, agent report, web UI) takes its text from here so
no screen can say more than is true. Pure Python.
"""

from __future__ import annotations

from typing import Any

HISTORY_FREE_LIMITATION = (
    "This document was imported as geometry only: it has no feature history, sketches, constraints or "
    "parameters. Features listed as recognized are inferred from the shape, not the original design."
)

CONVERSION_LIMITS: dict[str, dict[str, Any]] = {
    "STEP": {
        "label": "STEP (ISO 10303)",
        "keeps": [
            "exact boundary geometry (solid faces, edges)",
            "units (millimetres here)",
        ],
        "loses": [
            "feature history",
            "sketches and constraints",
            "parameters and names",
            "colors, layers and PMI (not exported)",
        ],
        "exact": True,
        "mesh": False,
        "summary": "Exact solid geometry, no feature history.",
    },
    "IGES": {
        "label": "IGES",
        "keeps": ["boundary surfaces; the solid is closed again from them on re-read"],
        "loses": [
            "feature history",
            "sketches and constraints",
            "parameters and names",
            "a guaranteed solid (an open shell cannot be imported)",
        ],
        "exact": True,
        "mesh": False,
        "summary": "Surfaces rather than a solid, no feature history; older format, prefer STEP.",
    },
    "STL": {
        "label": "STL (triangle mesh)",
        "keeps": ["an approximate surface made of triangles"],
        "loses": [
            "exact curved surfaces (they become triangles)",
            "feature history",
            "units",
            "any possibility of editing the model",
        ],
        "exact": False,
        "mesh": True,
        "summary": "Approximate triangle mesh; volume is only approximately preserved. Export only.",
    },
    "FCStd": {
        "label": "FreeCAD document",
        "keeps": ["the full feature history and parameters"],
        "loses": [],
        "exact": True,
        "mesh": False,
        "summary": "Native document with feature history.",
    },
}

EXPORT_FORMATS = ("STEP", "IGES", "STL")
IMPORT_FORMATS = ("STEP", "IGES")


def normalize_format(name: str) -> str:
    """Canonical spelling (``step``, ``stp`` -> ``STEP``; ``igs`` -> ``IGES``; ``fcstd`` -> ``FCStd``). Unknown stays upper-case."""
    key = name.strip().lstrip(".").lower()
    aliases = {
        "step": "STEP",
        "stp": "STEP",
        "iges": "IGES",
        "igs": "IGES",
        "stl": "STL",
        "fcstd": "FCStd",
    }
    return aliases.get(key, key.upper())


def limits_for(fmt: str) -> dict[str, Any]:
    """The limits entry for ``fmt``; an unknown format gets an honest 'nothing is promised' entry."""
    entry = CONVERSION_LIMITS.get(normalize_format(fmt))
    if entry is not None:
        return dict(entry)
    return {
        "label": fmt,
        "keeps": [],
        "loses": ["unknown"],
        "exact": False,
        "mesh": False,
        "summary": "Unknown format; nothing is promised.",
    }
