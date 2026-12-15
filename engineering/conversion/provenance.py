"""Reading provenance and recognized features from a C15 inspection (F22). Pure Python."""

from __future__ import annotations

from typing import Any

from engineering.conversion.limits import HISTORY_FREE_LIMITATION


def is_history_free(inspection: dict[str, Any] | None) -> bool:
    """True only when the inspection says so. A missing ``provenance`` is not assumed to be either."""
    if not inspection:
        return False
    return (inspection.get("provenance") or {}).get("feature_history") == "none"


def limitation_lines(inspection: dict[str, Any] | None) -> list[str]:
    """Report limitation text for a history-free document; empty for anything else."""
    return [HISTORY_FREE_LIMITATION] if is_history_free(inspection) else []


def recognized_lines(inspection: dict[str, Any] | None) -> list[str]:
    """One plain line per recognized feature, always labelled as recognized, never as original."""
    if not is_history_free(inspection):
        return []
    lines: list[str] = []
    for item in (inspection or {}).get("recognized", {}).get("features", []):
        kind = item.get("type", "feature")
        detail = ""
        if kind == "hole":
            detail = f" diameter {item.get('diameter_mm')} mm"
        elif kind == "extrusion":
            detail = f" length {item.get('length_mm')} mm"
        lines.append(
            f"Recognized, not original: {kind}{detail} (confidence {item.get('confidence')}, "
            f"fit {item.get('fit_residual_mm')} mm)"
        )
    unrec = (inspection or {}).get("recognized", {}).get("unrecognized", {})
    if unrec.get("face_count"):
        lines.append(
            f"Not recognized: {unrec['face_count']} faces ({', '.join(f'{k} {v}' for k, v in unrec.get('by_surface', {}).items())})"
        )
    return lines
