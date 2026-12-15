"""Scoring of an interpretation against a known list of dimensions (F25 accuracy report). Pure.

Every dimension item falls in exactly one bucket:

* ``clean_correct``: status ``ok`` and its kind and value are in the truth list;
* ``silent_wrong``: status ``ok`` but not in the truth list. This is the number that must be 0: a wrong value that
  nobody is asked about;
* ``flagged_recoverable``: uncertain or conflict, and one of its readings (value or candidate) is in the truth list,
  so a person can fix it with one decision;
* ``unit_blocked``: waiting for a unit (``unit_unknown``): the text may be right but no value exists until the
  sheet unit is stated (one decision for the whole sheet);
* ``flagged_other``: uncertain or conflict and no reading matches (noise the person must reject).

``missing`` are truth entries no item covers. Matching is a multiset match (each truth entry is used once).
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from engineering.drawing_intake.models import DrawingInterpretation

TOL = 1e-6


def _key(kind: str, value: float) -> tuple[str, float]:
    return (kind, round(value, 4))


def truth_counter(truth: dict[str, Any]) -> Counter[tuple[str, float]]:
    out: Counter[tuple[str, float]] = Counter()
    for v in truth["diameters_mm"]:
        out[_key("diameter", v)] += 1
    for v in truth["lengths_mm"]:
        out[_key("length", v)] += 1
    return out


def score(interp: DrawingInterpretation, truth: dict[str, Any]) -> dict[str, Any]:
    left = truth_counter(truth)
    total = sum(left.values())
    items = [i for i in interp.items if i.kind in ("length", "diameter", "radius")]
    clean_correct = silent_wrong = recoverable = other = blocked = 0
    wrong: list[str] = []
    reasons: Counter[str] = Counter()
    # clean first, so a clean item is never starved by a flagged one
    for i in items:
        if i.status == "ok" and i.value_mm is not None:
            k = _key(i.kind, i.value_mm)
            if left[k] > 0:
                left[k] -= 1
                clean_correct += 1
            else:
                silent_wrong += 1
                wrong.append(f"{i.raw_text} -> {i.kind} {i.value_mm:g}")
    for i in items:
        if i.status in ("uncertain", "conflict"):
            reasons.update(i.reasons)
            if "unit_unknown" in i.reasons:
                blocked += 1
                continue
            readings = [(i.kind, i.value_mm)] if i.value_mm is not None else []
            readings += [(c["kind"], c["value_mm"]) for c in i.candidates]
            hit = next(
                (k for k in (_key(kd, v) for kd, v in readings) if left[k] > 0), None
            )
            if hit is not None:
                left[hit] -= 1
                recoverable += 1
            else:
                other += 1
    missing = sum(left.values()) - 0
    return {
        "truth": total,
        "items_read": len(items),
        "clean_correct": clean_correct,
        "silent_wrong": silent_wrong,
        "flagged_recoverable": recoverable,
        "unit_blocked": blocked,
        "flagged_other": other,
        "missing": missing,
        "recall_clean": round(clean_correct / total, 3) if total else 0.0,
        "recall_found": round((clean_correct + recoverable) / total, 3)
        if total
        else 0.0,
        "silent_error_rate": round(silent_wrong / (clean_correct + silent_wrong), 3)
        if clean_correct + silent_wrong
        else 0.0,
        "pending": len(interp.pending_ids),
        "unit": interp.unit,
        "flag_reasons": dict(reasons),
        "silent_wrong_items": wrong,
    }
