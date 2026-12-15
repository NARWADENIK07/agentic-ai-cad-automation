# F25 accuracy report: drawing intake on the flagship plate

One drawing (the F24 flagship: 120 x 80 x 10 mm plate, four 6 mm holes, A3 ISO, 1:1; 15 dimension texts), made by our own drawing engine. **n = 1 and synthetic**: this is a regression baseline, not a claim about real drawings, whose fonts, dimension styles and scan quality will differ. Truth list: `tests/fixtures/drawing_intake/flagship_plate.truth.json`.

Buckets: **clean correct** (status ok, in the truth list); **silent wrong** (status ok, not in the truth list; must be 0); **flagged recoverable** (uncertain or conflict, one reading matches the truth, one decision fixes it); **unit blocked** (waiting for the sheet unit, which a person states once: the table below shows the scan row again after that decision); **flagged other** (noise to reject); **missing** (truth entries no item covers). *Recall clean* = clean correct / 15 (no human needed); *recall found* adds flagged recoverable (a human decision needed).

| Path | Items read | Clean correct | Silent wrong | Flagged recoverable | Unit blocked | Flagged other | Missing | Recall clean | Recall found | Pending decisions | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|
| PDF text layer (`pypdf`) | 15 | 15 | 0 | 0 | 0 | 0 | 0 | 100% | 100% | 2 | 0.0 |
| OCR, PNG at 200 dpi | 13 | 7 | 0 | 4 | 0 | 2 | 4 | 47% | 73% | 7 | 1.1 |
| OCR, PNG at 100 dpi | 13 | 6 | 0 | 5 | 0 | 2 | 4 | 40% | 73% | 8 | 0.7 |
| OCR, scanned PDF (JPEG page image) | 13 | 0 | 0 | 0 | 11 | 2 | 15 | 0% | 0% | 13 | 0.9 |
| OCR, scanned PDF (JPEG page image), after the person states the sheet unit (mm) | 13 | 7 | 0 | 4 | 0 | 2 | 4 | 47% | 73% | 7 | 0.0 |

## Notes per path

- **PDF text layer (`pypdf`)**: unit read: `mm`; flag reasons: `none`; role guesses: `{'plate_length': '120.00', 'hole_diameter': 'Ø6.00'}`; silent wrong items: `none`.
- **OCR, PNG at 200 dpi**: unit read: `mm`; flag reasons: `{'diameter_symbol_suspected': 4, 'role_guess': 1, 'merged_labels': 2}`; role guesses: `{'hole_diameter': '06.00', 'plate_length': '120.00'}`; silent wrong items: `none`.
- **OCR, PNG at 100 dpi**: unit read: `mm`; flag reasons: `{'diameter_symbol_suspected': 4, 'role_guess': 1, 'merged_labels': 2, 'stray_glyph': 1}`; role guesses: `{'hole_diameter': '06.00', 'plate_length': '120.00'}`; silent wrong items: `none`.
- **OCR, scanned PDF (JPEG page image)**: unit read: `None`; flag reasons: `{'diameter_symbol_suspected': 4, 'unit_unknown': 11, 'merged_labels': 2}`; role guesses: `{}`; silent wrong items: `none`.
- **OCR, scanned PDF (JPEG page image), after the person states the sheet unit (mm)**: unit read: `mm`; flag reasons: `{'diameter_symbol_suspected': 4, 'role_guess': 1, 'merged_labels': 2}`; role guesses: `{'hole_diameter': '06.00', 'plate_length': '120.00'}`; silent wrong items: `none`.

## Known failure types

- **Lost diameter sign (OCR):** `Ø6.00` read as `06.00` at confidence 0.9 to 0.99. Caught by the leading-zero rule; a lost sign that returns a plain `6.00` cannot be told from a length by text, so every value that gets a role is critical and always needs a person.
- **Merged labels (OCR):** touching labels read as one (`70.000.00`, `10.00.00`). Conflict, no value, must be corrected or rejected.
- **Stray glyphs (OCR):** arrowheads read as `个`, `V`, or stuck to a number. Lone glyphs are dropped, attached ones flagged.
- **Lost unit note (scans):** small title-block text may not be read; then no value carries a unit and each must be corrected by hand.
- **Hole positions and the plate width and thickness are not assigned:** roles are guessed only for the largest length and a single diameter value; the agent asks for the rest. Pairing dimension lines with features is out of scope.

Regenerate with `python scripts/f25_accuracy.py`. The unit tests assert the invariants (PDF path exact, no silent wrong on any path), not these exact OCR counts.
