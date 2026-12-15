# F22 — STEP/IGES import and export, honest conversion

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F07 |
| Spec depth | detailed |
| Branch | `feature/F22-step-conversion` |

## 1. Goal

Move geometry in and out reliably, and be explicit about what is not recovered: STEP, IGES and STL carry boundary geometry, not feature history. An imported file is a **history-free solid**. Everything the system says about it (inspection, report, API, UI) must say so.

## 2. Read first

- `docs/plan/CONTRACTS.md` C7, C8, C13, C15
- `docs/plan/CODEMAP.md` (adapter export, runtime, uploads)
- `cad_engine/runtime/freecad_runtime.py` (`_export_step`, `_measure_holes`, `inspect_document`), `cad_engine/executor/primitives.py` (`export_step`), `cad_adapters/freecad/adapter.py`, `backend/app/services/uploads.py`, `backend/app/services/documents.py`

## 3. Build (order)

1. **Runtime and executor (FreeCAD side).**
   - `export_step` is generalized into `export_geometry` (formats `STEP`, `IGES`, `STL`; `export_step` kept as a thin wrapper). Output `<workspace>/exports/<name>.<ext>`, never overwritten, source never saved. Each file is checked for header (`ISO-10303-21`; IGES start/terminate records; STL ascii `solid` or binary size = 84 + 50 x triangles), non-empty, and **re-imported**: volume, bounding box and solid count compared with tolerances from the request (default from `Tolerances`). STL is a mesh: volume is compared with a looser relative tolerance (0.5 %) and the result says `mesh: true`, `exact: false`. Failure is `EXPORT_FAILED` with the measured values in `details`.
   - New read-write operation `import_geometry` (own method `PrimitiveExecutor.import_geometry(file, name)`, not reachable through `execute`): reads STEP/IGES into a new `.FCStd` containing one `Part::Feature` named `ImportedShape` and no Body; writes `doc.Meta` keys `cadstudio_feature_history=none`, `cadstudio_source_format`, `cadstudio_source_sha256`. Checks: file exists, at least one solid, shape valid, solid count, volume > 0, bbox. Missing, empty, corrupt or shell-only files return `IMPORT_FAILED` (`details.reason`: `unreadable`, `no_solid`, `empty`, `too_large`) and write no document. IGES/STEP units are converted by FreeCAD to mm; the result records it.
   - Feature recognition v0, in the runtime, only for documents whose `feature_history` is `none`: `recognized_features` = cylindrical holes (reuse `_measure_holes`: diameter, center, axis, depth) and, when the solid is a prism (two parallel planar end faces joined by faces parallel to the axis), one `extrusion` with axis and length. Each item has `origin: "recognized_not_original"` and `confidence` (`high` for analytic cylinder/plane matches, otherwise `low`). `unrecognized` reports counts of faces by surface type that no feature explains (fillets, bores with inner steps, free-form). Never claims design intent, order or parameters.

   **Recognition guards (a recognizer that is silently wrong is worse than one that is unsure):** confidence comes from measured fit, never from surface type alone. `high` needs a full 360 degree cylinder, radius residual under 0.01 mm and an axis consistent with the face normals; anything weaker is `low` or unrecognized. A hole needs a cylindrical wall with full span; partial arcs, slots, cones (countersinks) and stepped bores are not holes and go to `unrecognized` with a reason. An extrusion needs exactly two planar end faces and every lateral face parallel to the axis within a stated angle tolerance; tapered, stepped, filleted-outline and free-form solids are not extrusions. Conflicting evidence reports less, never a guess. Mostly B-spline solids return no recognized features. Every recognized item carries a numeric `fit_residual_mm`.
2. **Inspection model (C15, additive).** `inspect_document` on an imported document returns `provenance` {`feature_history: "none"`, `source_format`, `source_sha256`, `imported: true`}, `body` built from `ImportedShape` (id `ImportedShape`), `features: []`, plus `recognized`: {`features`, `unrecognized`, `note`}. Native documents get `provenance.feature_history: "full"`.
3. **Adapter (C7, C8).** `FreeCADAdapter.export_document` accepts `STEP`, `IGES`, `STL`, `FCStd`, `GLB`. `import_document` stays FCStd copy (F21); new optional protocol `GeometryImporter.import_geometry(name, file, source_format)` in `cad_adapters/base`, implemented by FreeCAD and Mock, not by the bridge (`CAPABILITY_UNSUPPORTED`). Capability report: `formats.export` lists what the Part module supports (probed, not hard-coded), `formats.import` = `["FCStd", "STEP", "IGES"]` when Part is present; `export_document` reason text updated; `features.feature_recognition: true`. Mock mirrors this with deterministic data.
4. **Round-trip validation** (`engineering/conversion/`, pure, no CAD library): `RoundTripReport` (before/after bbox, volume, solid count, per-check status, tolerance, `exact`), `compare_round_trip()`, `CONVERSION_LIMITS` (the one list of wording: what each format keeps and loses). The adapter fills it from the runtime's numbers; the report is stored with the export artifact.
5. **API (C11, additive).** `POST .../documents/{name}/import?format=fcstd|step|iges` (default `fcstd`, existing behavior kept). STEP/IGES upload uses the same size limit and streaming, is checked by header before FreeCAD sees it, runs `import_geometry` on a scratch copy, and only on success creates revision 1 (`kind=initial`, `validation_status` from the import checks). A failed import creates no revision, no document row and leaves no file. `POST .../documents/{name}/export` takes `format` STEP|IGES|STL|FCStd and returns the file plus the round-trip report and `limits`. Document and inspect views carry `provenance`. Roles: import `engineer+`, export `viewer+` (as today).
6. **Agent wording.** No new intent. `agent_core/execution/report.py` and the change flow add the limitation line from `CONVERSION_LIMITS` whenever the document has `feature_history: none`: "Imported geometry has no feature history; recognized features are inferred, not original." `modify_parameter` on such a document resolves no parameter and stops with a clear clarification/limit message (via the existing `find_parameter` path), never a guess.
7. **UI (small).** Document page: a "Geometry only" chip and the limits text for history-free documents; recognized features shown under "Recognized, not original"; import dialog accepts `.step .stp .iges .igs`; export menu offers STEP, IGES, STL with the one-line limit of each. Vitest plus one Playwright flow on the stub backend.

## 4. Out of scope (do not build)

- Full history reconstruction, parametric re-creation of imported geometry
- Mesh repair, STL import, mesh-to-solid
- Assemblies and multi-body STEP structure (F23); colors, layers, PMI
- Import through the bridge; agent intents for import/export
- Changes to the revision store schema

## 5. Contracts touched

C7 (optional `GeometryImporter`), C8 (format lists, `feature_recognition`), C13 (runtime ops `export_geometry`, `import_geometry`; `export_step` kept), C15 (`provenance`, `recognized`), C11 (import `format`, export `format`). One ADR (D-033), Contracts version 1.9, no shape broken. `IMPORT_FAILED` and `EXPORT_*` codes already exist; no new code.

## 6. Tests required

- Unit (no FreeCAD): `compare_round_trip` pass/fail and tolerance edges; limits wording; header checks for STEP/IGES/STL; Mock adapter conformance for new formats; capability report from probe data; recognition result model; API import validation order (bad header, oversize, empty).
- FreeCAD: flagship plate exported to STEP, IGES and STL and re-imported within tolerance (bbox 120 x 80 x 10, volume, 1 solid); STEP import creates a Body-less document with `feature_history: none`; recognition finds the 4 corner holes and the extrusion on the imported plate, reports `recognized_not_original`; a filleted part leaves `unrecognized` faces; **negative recognition tests:** a hole at a small angle to Z, a countersink cone, a half-cylinder slot, a tapered prism, a stepped prism, a filleted-outline plate and a lofted/B-spline solid are never reported `high` (and never as hole or extrusion where the guards say no); a perturbed-radius cylinder is downgraded to `low`; the flagship plate keeps `high` for 4 holes and the extrusion; unit test of the confidence function at each threshold; invariant: no `high` item above the residual limit and none without `fit_residual_mm`; corrupt, empty, truncated and shell-only STEP return `IMPORT_FAILED`.
- API: imported STEP is history-free in the inspect view; corrupt file returns `IMPORT_FAILED` (422), no revision and no document row; export returns report and limits; existing FCStd import tests unchanged; a modify request on an imported document is refused with the history-free message.
- Web: Vitest for wording model; Playwright for import STEP then view chip and recognized list.
- Existing suites keep passing (Python, Vitest, Playwright).

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] STEP, IGES and STL export verified by re-import with a stored round-trip report; STL marked as mesh and inexact
- [ ] STEP and IGES import yields a Body-less document labeled `feature_history: none` in `doc.Meta`, inspection, API and UI
- [ ] Recognition v0 reports holes and simple extrusions with `recognized_not_original`, confidence and unrecognized counts
- [ ] A corrupt file returns `IMPORT_FAILED` and creates no revision
- [ ] Conversion limits documented in CODEMAP and shown in the UI/report wording
- [ ] ADR D-033, CONTRACTS 1.9, CODEMAP, PROGRESS updated
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Supported formats per adapter
- Recognition rules and their limits

**Supported formats per adapter** (from the capability report, never hard-coded):
- FreeCAD (Part module present): export `FCStd STEP IGES STL` (+ `GLB` preview), import `FCStd STEP IGES`. Without Part: `FCStd` only.
- Mock: whatever `export_formats` and `import_formats` the test passes (header-checked, no geometry).
- Bridge: no `GeometryImporter` and no `DocumentImporter`; STEP export through a bridge works only for documents already on the device (unchanged).

**Where it lives:** runtime `export_geometry`, `import_geometry`, `_recognize_features` in `cad_engine/runtime/freecad_runtime.py`; executor `export_geometry()`, `import_geometry()`; `GeometryImporter` in `cad_adapters/base/adapter.py`; wording and verdicts in `engineering/conversion/`; API in `backend/app/services/conversion.py` and `api/v1/documents.py`; UI in `apps/web/src/features/conversion/`. Decisions: ADR D-033. Limits table: CODEMAP "Conversion limits".

**Recognition rules and their limits**
- Confidence comes only from `fit_residual_mm` (`high` <= 0.01 mm, `low` <= 0.1 mm, otherwise not recognized). Residuals are measured: sampled distance from the axis, radius spread and axis offset for holes; vertex distance from the two end planes for extrusions. An analytic cylinder fits to about 1e-9, so `low` arises from merged near-coaxial walls (radius step up to 0.1 mm), a coaxial cone touching the wall, tilted end faces, or an ambiguous extrusion axis.
- Holes: concave, full 360 degree cylindrical walls; split walls are merged when coaxial (0.5 degrees, 0.1 mm) and touching along the axis; a flat disc closing the wall is a blind-hole bottom (explained); stepped or counterbored bores and partial cylinders are never holes.
- Extrusion: exactly two opposite planar end faces and every other face planar or cylindrical and parallel to the axis within 0.5 degrees. A plain block is valid along three axes: reported once, `axis_ambiguous`, `low`, shortest axis. Vertical corner rounding stays an extrusion; end-face fillets, tapers, steps and cones do not.
- Skipped above 2000 faces (`status: skipped`). Free-form (B-spline) solids recognize nothing. Tilted holes keep their measured axis, `axis_aligned: false`.
- **Downstream caution (F23, F24):** `extrusion` means two planar ends with every side face parallel to one axis. A plate with rounded corners, slots or through-holes qualifies, so it is not "a plain rectangular prism". Use the end-face loop geometry and `profile_loops`, not the label alone, for outlines, views, dimensions, clearances or bounding-box assumptions. The item may need outline detail (arc counts, polygonal or not), which would be a contract extension through an ADR.
- Not done: blind-hole bottoms other than flat, countersink and counterbore recognition, patterns, fillets, pockets, anything about order or intent.

**Gotchas**
- IGES re-reads as a face compound with no solid; the app closes a watertight shell or fails. IGES import of a surface-only model is `IMPORT_FAILED` (`no_solid`).
- The API error envelope hides `details` (C11); the UI and tests read the message. `details.reason` is available to services and the agent only.
- Provenance of stored revisions lives inside `validation_report` (no migration). Older revisions say `unknown`.
- `ApiRuntime.tolerances` (default `Tolerances()`) drives the app-side verdict; the executor keeps its own.
- Scratch documents `imp_*` and `exp_*` stay in the adapter workspace (same open issue as F10 and F21); converted export files stay under `<workspace>/conversions` with no purge.
- Test file names must be unique across folders (`test_conversion*.py` collided once); FreeCAD scripts must not be named `build.py`.
- The UI's short format texts mirror `CONVERSION_LIMITS`; change both together.
