"""Conversion wording, round-trip verdicts and provenance helpers (F22). Pure: no CAD library, no database."""

from engineering.conversion.limits import (
    CONVERSION_LIMITS,
    EXPORT_FORMATS,
    HISTORY_FREE_LIMITATION,
    IMPORT_FORMATS,
    limits_for,
    normalize_format,
)
from engineering.conversion.provenance import (
    is_history_free,
    limitation_lines,
    recognized_lines,
)
from engineering.conversion.roundtrip import (
    Check,
    Facts,
    RoundTripReport,
    compare_round_trip,
    facts_from,
    report_from_runtime,
)

__all__ = [
    "CONVERSION_LIMITS",
    "EXPORT_FORMATS",
    "HISTORY_FREE_LIMITATION",
    "IMPORT_FORMATS",
    "Check",
    "Facts",
    "RoundTripReport",
    "compare_round_trip",
    "facts_from",
    "is_history_free",
    "limitation_lines",
    "limits_for",
    "normalize_format",
    "recognized_lines",
    "report_from_runtime",
]
