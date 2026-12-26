"""Does the measured part have the size that was asked for? (CH-8, D-072 point 9). Lengths in mm.

A parameter can hold the new value while the solid does not show it, for example a 12 mm pad that a later cut
leaves 2 mm thick. Each requested value is compared with the solid itself: the outer size for the length, width
and height or thickness of a part, the measured holes for a diameter. A value with nothing to measure it on is
``unmeasured`` (C14), never ``pass``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from engineering.change_intelligence.graph import feature_map
from engineering.change_intelligence.models import ChangeRecord

_AXES = {"box_length": 0, "plate_length": 0, "box_width": 1, "plate_width": 1}


def _size(inspection: Mapping[str, Any]) -> list[float] | None:
    box = (inspection.get("body") or {}).get("bounding_box_mm") or {}
    size = box.get("size")
    return [float(v) for v in size] if size else None


def _diameters(inspection: Mapping[str, Any]) -> list[float]:
    holes = (inspection.get("body") or {}).get("holes") or []
    return [float(h["diameter_mm"]) for h in holes]


def _axis(before: Mapping[str, Any], change: ChangeRecord) -> int | None:
    """The axis (0, 1, 2) on which the outer size shows this parameter, or ``None``."""
    if change.parameter in _AXES:
        return _AXES[change.parameter]
    feats = feature_map(before)
    first_pad = next((fid for fid, f in feats.items() if f.get("type") == "pad"), None)
    if change.parameter == "length" and change.feature_id == first_pad:
        return 2
    return None


def requested_checks(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    changes: Sequence[ChangeRecord],
    tolerance_mm: float,
) -> list[dict[str, Any]]:
    """One C14 check ``requested_<feature>_<parameter>`` per change, measured on ``after``."""
    sizes, was = _size(after), _size(before)
    diameters = [
        c for c in changes if c.parameter == "diameter" and c.old_mm is not None
    ]
    concerned = [v for c in diameters for v in (c.old_mm, c.new_mm)]

    def among(values: list[float]) -> int:
        """How many holes have one of the old or new diameters."""
        return sum(any(abs(d - v) <= tolerance_mm for v in concerned) for d in values)  # type: ignore[operator]

    out: list[dict[str, Any]] = []
    for change in changes:
        measured: Any = None
        status, message = (
            "unmeasured",
            "Nothing on the solid shows this value directly.",
        )
        axis = _axis(before, change)
        if axis is not None and sizes and was and change.old_mm is not None:
            if abs(was[axis] - change.old_mm) <= tolerance_mm:
                measured = sizes[axis]
                ok = abs(measured - change.new_mm) <= tolerance_mm
                status, message = (
                    ("pass", "")
                    if ok
                    else ("fail", f"the part measures {measured:g} mm")
                )
            else:
                message = "The outer size of the part is not this dimension."
        elif change in diameters:
            old, new = _diameters(before), _diameters(after)
            if any(abs(d - change.old_mm) <= tolerance_mm for d in old):  # type: ignore[operator]
                measured = sorted(new)
                enough = among(new) >= among(old)
                ok = enough and any(abs(d - change.new_mm) <= tolerance_mm for d in new)
                shown = ", ".join(f"{d:g} mm" for d in sorted(set(new))) or "none"
                status, message = ("pass", "") if ok else (
                    "fail", f"{among(new)} of {among(old)} holes are left as asked (measured: {shown})"
                )  # fmt: skip
        out.append(
            {
                "id": f"requested_{change.feature_id}_{change.parameter}",
                "type": "dimension",
                "expected": change.new_mm,
                "measured": measured,
                "tolerance": tolerance_mm,
                "unit": "mm",
                "status": status,
                "message": message,
            }
        )
    return out


def already_there(
    inspection: Mapping[str, Any], changes: Sequence[ChangeRecord], tolerance_mm: float
) -> bool:
    """True when every requested value is the present one and the solid shows it (D-074).

    A value that the solid does not show (``unmeasured``) or contradicts is never called "already there".
    """
    return all(
        c.old_mm is not None and abs(c.new_mm - c.old_mm) <= tolerance_mm
        for c in changes
    ) and all(
        c["status"] == "pass"
        for c in requested_checks(inspection, inspection, changes, tolerance_mm)
    )


def nothing_to_change(document: str, values: Sequence[tuple[str, float]]) -> str:
    """The answer for a request that asks for what is there. ``values``: the name of each size and its mm."""
    parts = [
        (name if "." in name or "_" in name else f"the {name}", f"{mm:g} mm")
        for name, mm in values
    ]
    if len(parts) == 1:
        said = f"{parts[0][0]} of {document} is already {parts[0][1]}"
    else:
        each = [f"{name} is already {value}" for name, value in parts]
        said = f"in {document} {', '.join(each[:-1])} and {each[-1]}"
    return f"Nothing to change: {said}. No new revision was saved."


def with_checks(
    validation: Mapping[str, Any] | None, checks: list[dict[str, Any]]
) -> dict[str, Any]:
    """The validation report with ``checks`` added and its status worked out again (C14)."""
    report = dict(validation or {"status": "pass", "checks": []})
    report["checks"] = [*(report.get("checks") or []), *checks]
    found = {c["status"] for c in checks}
    if "fail" in found:
        report["status"] = "fail"
    elif "unmeasured" in found and report.get("status") == "pass":
        report["status"] = "warn"
    return report


def mismatch_message(
    checks: list[dict[str, Any]], changes: Sequence[ChangeRecord]
) -> str | None:
    """The sentence for the user when a check failed, else ``None``."""
    bad = [
        f"{c.feature_id}.{c.parameter} should be {c.new_mm:g} mm, but {k['message']}"
        for c, k in zip(changes, checks, strict=True)
        if k["status"] == "fail"
    ]
    return f"The result is not what was asked: {'; '.join(bad)}." if bad else None
