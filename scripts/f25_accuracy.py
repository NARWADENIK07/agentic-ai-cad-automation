"""Write ``docs/plan/reports/F25_accuracy.md``: how well drawing intake reads the F24 flagship plate on each path.

    python scripts/f25_accuracy.py            # run the paths that are installed and write the report
    python scripts/f25_accuracy.py --print    # print only

Paths: PDF text; OCR of the 200 dpi and 100 dpi PNG; OCR of a scanned PDF (JPEG page image). The OCR paths need the
optional packages in requirements-vision.txt and are reported as ``not run`` when missing. One drawing only.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common.errors import CADError  # noqa: E402
from engineering.drawing_intake.accuracy import score  # noqa: E402
from engineering.drawing_intake.confirm import set_sheet_unit  # noqa: E402
from engineering.drawing_intake.service import read_drawing  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "drawing_intake"
REPORT = ROOT / "docs" / "plan" / "reports" / "F25_accuracy.md"
PATHS = [
    ("PDF text layer (`pypdf`)", "flagship_plate.pdf"),
    ("OCR, PNG at 200 dpi", "flagship_plate_200dpi.png"),
    ("OCR, PNG at 100 dpi", "flagship_plate_100dpi.png"),
    ("OCR, scanned PDF (JPEG page image)", "flagship_plate_scan.pdf"),
]


def run() -> list[dict]:
    truth = json.loads((FIX / "flagship_plate.truth.json").read_text(encoding="utf-8"))
    out = []
    for label, name in PATHS:
        started = time.perf_counter()
        try:
            interp = read_drawing((FIX / name).read_bytes(), name=name)
            row = {
                "label": label,
                "file": name,
                "seconds": round(time.perf_counter() - started, 1),
                **score(interp, truth),
                "roles": {i.field: i.raw_text for i in interp.items if i.field},
            }
        except CADError as exc:
            row = {
                "label": label,
                "file": name,
                "not_run": f"{exc.details.get('reason', exc.code.value)}",
            }
        out.append(row)
        if (
            "not_run" not in row and interp.unit is None
        ):  # one decision by a person: the sheet unit
            started = time.perf_counter()
            stated = set_sheet_unit(interp, "mm")
            out.append(
                {
                    "label": f"{label}, after the person states the sheet unit (mm)",
                    "file": name,
                    "seconds": round(time.perf_counter() - started, 1),
                    **score(stated, truth),
                    "roles": {i.field: i.raw_text for i in stated.items if i.field},
                }
            )
    return out


def render(rows: list[dict]) -> str:
    lines = [
        "# F25 accuracy report: drawing intake on the flagship plate",
        "",
        "One drawing (the F24 flagship: 120 x 80 x 10 mm plate, four 6 mm holes, A3 ISO, 1:1; 15 dimension texts), made by our "
        "own drawing engine. **n = 1 and synthetic**: this is a regression baseline, not a claim about real drawings, whose "
        "fonts, dimension styles and scan quality will differ. Truth list: `tests/fixtures/drawing_intake/flagship_plate.truth.json`.",
        "",
        "Buckets: **clean correct** (status ok, in the truth list); **silent wrong** (status ok, not in the truth list; must be 0); "
        "**flagged recoverable** (uncertain or conflict, one reading matches the truth, one decision fixes it); **unit blocked** (waiting for the sheet unit, "
        "which a person states once: the table below shows the scan row again after that decision); **flagged other** "
        "(noise to reject); **missing** (truth entries no item covers). *Recall clean* = clean correct / 15 (no human needed); "
        "*recall found* adds flagged recoverable (a human decision needed).",
        "",
        "| Path | Items read | Clean correct | Silent wrong | Flagged recoverable | Unit blocked | Flagged other | Missing | Recall clean | Recall found | Pending decisions | Seconds |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        if "not_run" in r:
            lines.append(
                f"| {r['label']} | not run ({r['not_run']}) | | | | | | | | | | |"
            )
            continue
        lines.append(
            f"| {r['label']} | {r['items_read']} | {r['clean_correct']} | {r['silent_wrong']} | {r['flagged_recoverable']} | "
            f"{r['unit_blocked']} | {r['flagged_other']} | {r['missing']} | {r['recall_clean']:.0%} | {r['recall_found']:.0%} | {r['pending']} | {r['seconds']} |"
        )
    lines += ["", "## Notes per path", ""]
    for r in rows:
        if "not_run" in r:
            continue
        lines.append(
            f"- **{r['label']}**: unit read: `{r['unit']}`; flag reasons: `{r['flag_reasons'] or 'none'}`; "
            f"role guesses: `{r['roles']}`; silent wrong items: `{r['silent_wrong_items'] or 'none'}`."
        )
    lines += [
        "",
        "## Known failure types",
        "",
        "- **Lost diameter sign (OCR):** `Ø6.00` read as `06.00` at confidence 0.9 to 0.99. Caught by the leading-zero rule; a lost sign that "
        "returns a plain `6.00` cannot be told from a length by text, so every value that gets a role is critical and always needs a person.",
        "- **Merged labels (OCR):** touching labels read as one (`70.000.00`, `10.00.00`). Conflict, no value, must be corrected or rejected.",
        "- **Stray glyphs (OCR):** arrowheads read as `个`, `V`, or stuck to a number. Lone glyphs are dropped, attached ones flagged.",
        "- **Lost unit note (scans):** small title-block text may not be read; then no value carries a unit and each must be corrected by hand.",
        "- **Hole positions and the plate width and thickness are not assigned:** roles are guessed only for the largest length and a single "
        "diameter value; the agent asks for the rest. Pairing dimension lines with features is out of scope.",
        "",
        "Regenerate with `python scripts/f25_accuracy.py`. The unit tests assert the invariants (PDF path exact, no silent wrong on any path), "
        "not these exact OCR counts.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--print", action="store_true")
    args = parser.parse_args()
    text = render(run())
    if args.print:
        print(text)
    else:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(text, encoding="utf-8")
        print(f"wrote {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
