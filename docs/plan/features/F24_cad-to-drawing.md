# F24 — CAD-to-drawing

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F07 |
| Spec depth | detailed |
| Branch | `feature/F24-cad-to-drawing` |

> **Detailed spec** written at the start of F24 after a spike on the installed FreeCAD 1.1.4 (snap, Linux). Spike scripts: `output/spike_f24/` (git-ignored).

## 1. Goal

Generate dimensioned technical drawings from parts using the adapter's drawing capability, reviewable and exportable.

## 2. Read first

- `docs/plan/CONTRACTS.md` C5, C8, C14
- `docs/plan/CODEMAP.md`
- TechDraw availability in the installed FreeCAD version

## 3. Build

**Spike facts (FreeCAD 1.1.4, headless `freecadcmd`):** `import TechDraw` works; `TechDraw::DrawPage`, `DrawSVGTemplate` (template `Mod/TechDraw/Templates/Default_Template_A4_Landscape.svg` and an `ISO/` folder) and `DrawViewPart` with `Source`, `Direction`, `Scale` recompute and give visible edges; `TechDraw.writeDXFPage` works. **`TechDrawGui` cannot load in a console application, so `exportPageAsPdf` and `exportPageAsSvg` do not exist headless.** Step 1 confirmed headless dimensions: `DistanceX`, `DistanceY` and `Diameter` measured 120.0, 80.0 and 6.0 mm on the flagship-size plate (ADR D-035). Gotcha: vertex Y and edge-geometry Y have opposite signs in view coordinates.

**Design (to be recorded as ADR D-035):** the runtime does not rely on TechDraw's own PDF/SVG export. It takes the visible edges of each view (`getVisibleEdges`, discretized), the dimension values and the sheet frame, and writes the SVG itself; a small dependency-free vector PDF writer (lines, text, no fonts beyond the 14 standard) in `engineering/drawing_engine/` renders the same drawing model to PDF. No new package (rule 12). Dimensions are **not** read back from TechDraw's label; the app measures them from the view geometry and from the model independently (rule 6).

**Steps**
1. **DONE** Spike close-out: headless dimension creation and measurement confirmed on a 120 x 80 x 10 plate with four 6 mm holes; `DECISIONS.md` D-035 written.
2. Pure package `engineering/drawing_engine/`: `models.py` (`DrawingSpec`, `ViewSpec`, `DimensionSpec`, `DrawingReport`; mm, scale as ratio, sheet `A4|A3|A2|A1|A0` landscape, standard `ISO|ASME`), `plan.py` (dimension selection from the feature inspection: overall X, Y, Z size on the views that show them; every hole diameter and center position from `body.holes`; nothing invented, a hole without a measured position is listed as skipped), `verify.py` (independent checks, below), `svg.py`, `pdf.py` (render the drawing model).
3. Schemas `cad_engine/schemas/drawing.py` and four operations: `create_drawing` (source part document, sheet, standard, units, scale or `auto` = largest standard scale that fits, never a guess when null), `add_view` (`front|top|right|isometric`, position on sheet), `add_dimension` (view, kind `length|diameter|position`, feature reference by geometry such as hole index or overall axis, never CAD names), `export_drawing` (`SVG|PDF`, read-only on the document, writes `<workspace>/exports/<name>.<ext>`, never overwrites).
4. Runtime handlers in `freecad_runtime.py` (new section "drawings (F24)"), registered like F23; the drawing is a **new document** that links the part by name and sha256; the part document is never modified.
5. Adapters: FreeCAD capability `features.drawing` true only when TechDraw probes true (already probed), four rows in the operation table with `reasons` otherwise; `MockAdapter` simulates a drawing from scripted inspections; capability matrix regenerated.
6. Change-impact analyzer: register a `drawings` analyzer through `register()` (F21 handoff) **only if** drawings are stored somewhere to read. They are not stored in projects in this feature, so this stays `not_analyzed` and is logged as an open issue, same as F23.
7. Fixtures: `tests/fixtures/drawings/flagship_plate.drawing.json` (the expected dimension list for the 120 x 80 x 10 mm plate with 4 holes), plus the generated SVG for review.

**Dimension selection:** start from the feature parameters and the measured geometry. Overall size is always included. Holes: one diameter and one X and Y position each, up to 16 holes; more is listed as `not_dimensioned` with a reason. Every dimension carries `source` (`feature_parameter|measured|derived`) and appears in the drawing report for review. No chains, tolerances, GD&T, or auto-placement cleverness beyond a fixed offset layout.

**Validation (C14 ids, new):** `drawing_present`, `view_count` (expected equals actual), `view_<id>_scale` (equals the sheet scale within 1e-6), `view_<id>_visible_edges` (more than zero), `dimension_present_<id>` (every driving dimension of the plan exists), `dimension_value_<id>` (value in the drawing versus the model measured on the source document, tolerance C3 0.01 mm), `sheet_fit_<view>` (view bounding box inside the sheet frame), `export_nonempty` and `export_reread` (SVG parses as XML and contains the dimension texts; PDF starts with `%PDF-`, has `%%EOF`, nonzero size and the page count is read back). A mismatch is a failed check and the call is `GEOMETRY_VALIDATION_FAILED`. The report says geometry only, never "compliant".

## 3a. Agent and API reach (limited on purpose)

Adapter-only, like F23. No agent intent, API route or UI. Risk (C12): `export_drawing` and `create_drawing` into a new document are `low`; nothing here edits an existing part.

## 4. Out of scope (do not build)

- Full GD&T
- Company templates beyond one configurable default

## 5. Contracts touched

C5 (four operation names), C8 (`features.drawing`, operation rows), C13 (four runtime operations), C14 (drawing check ids), C15 (`inspect_drawing`-style data in the `create_drawing` result: views, dimensions with source, skipped items). Version 1.11 with ADR D-035.

## 6. Tests required

- Flagship plate drawing contains front and top views with overall and hole dimensions matching the model
- A mismatched dimension is flagged by validation
- Export produces a non-empty PDF: starts `%PDF-`, ends `%%EOF`, page count read back, dimension texts present in the SVG
- Unit tests (no FreeCAD): dimension planning from a scripted inspection, skipped holes with reasons, PDF and SVG writers, mock adapter, schema rejection of null scale or missing sheet, drawing never modifies the part (sha256 equal before and after)
- `freecad` tests: real TechDraw views on the plate, dimension values equal the model within 0.01 mm, a deliberately wrong dimension fails `dimension_value_<id>`

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] Fixture drawings committed under `tests/fixtures/drawings/` (`git ls-files`: `flagship_plate.drawing.json`, `flagship_plate.svg`)
- [x] Common DoD in `CLAUDE.md` satisfied: unit 997 passed + 1 skipped, FreeCAD 140 passed + 1 skipped, ruff clean, errors use C1/C2 codes (`GEOMETRY_VALIDATION_FAILED`, `CONFLICT`, `INVALID_PARAMETERS`, ...), no secrets or paths in results, CODEMAP, CONTRACTS 1.11, DECISIONS D-035 and PROGRESS updated, committed and tagged `F24-done`

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Drawing operation set
- Fixture locations and expected dimension lists

- **Operation set:** `create_drawing`, `add_view`, `add_dimension`, `export_drawing` (C5, C13). Schemas `cad_engine/schemas/drawing.py`; runtime section "drawings (F24)" in `cad_engine/runtime/freecad_runtime.py`; app-side export `PrimitiveExecutor._finish_export_drawing`; pure package `engineering/drawing_engine/`; mock `cad_adapters/mock/drawing.py`. Adapter-only: no agent intent, route, UI or storage.
- **Call chain** (each step reads a drawing document and writes a new one, like F23): `create_drawing(source_document=<part>, sheet, standard, scale | "auto"+views)` -> `add_view` per view (explicit sheet position; use `layout_views(sheet, (sx, sy, sz), views, scale, x_levels(inspection, views))`) -> `add_dimension` for every dimension of `plan_dimensions(inspection, views)` -> `export_drawing(format, name)`. A missing planned dimension fails export (`dimension_present_<id>`).
- **Flagship fixture** `tests/fixtures/drawings/flagship_plate.drawing.json`: 120 x 80 x 10 mm plate, four 8 mm through holes at (10,10) (110,10) (10,70) (110,70); A3 ISO 1:1, front and top; 15 dimensions: `overall_x` (top, 120), `overall_y` (top, 80), `overall_z` (front, 10), and per hole `hole_<k>_d`, `hole_<k>_x`, `hole_<k>_y` (top). Hole order `k` comes from the CAD measurement and is not the input order, so compare hole positions as a set. `flagship_plate.svg` is the real output. Auto scale on A3 for the two views is 1:1, on A4 for front, top and right 1:2.
- **Since 2026-12-23 (F33, D-057)** the reference `flagship_plate.svg` is first-angle and says so on the sheet; the F24 original was third-angle (`7dfe7fb`).
- **Numbers:** unit 997 passed + 1 skipped (32 new: 21 engine, 11 adapters); FreeCAD 140 passed + 1 skipped (9 new). The flagship test (plate, holes, 19 drawing calls, export) takes about 6 s on Linux; each operation is one FreeCAD process.
- **Gotchas:** (1) TechDraw view `Scale` is honoured only with `ScaleType = "Custom"`. (2) View edge and vertex Y both point down (the spike note about opposite signs was wrong; D-035 corrected). (3) FreeCAD's snap cannot read `/tmp`; scripts live under the repo. (4) A failed `add_dimension` leaves its saved document in the workspace (same as F23). (5) The conformance suite whitelists C5 names in `tests/adapters/conformance.py`; a new operation must be added there. (6) A `recognized` extrusion from F22 (geometry-only documents) has no `body.holes`; drawings of such parts get overall dimensions only, since `plan_dimensions` reads `body.holes` and `inspect_document` on imported shapes does not supply a Body. Not tested.
- **For F25 (drawing to CAD):** nothing here reads drawings; F25 starts from uploaded files. The drawing model (`DrawingModel`) is the vocabulary for what a drawing says; use `engineering/drawing_engine` types if F25 needs to represent extracted dimensions.
