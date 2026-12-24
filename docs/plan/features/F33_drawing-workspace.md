# F33 — CAD-to-Drawing workspace

| | |
|---|---|
| Phase | 8 Product surface |
| Milestone | M8 Drawing and knowledge workspace |
| Depends on | F24 (DONE), F18 (DONE), F13 (DONE) |
| Precondition | Chore **CH-1L Linux baseline with FreeCAD 1.1.x** recorded in `PROGRESS.md` → Environment facts (`BLUEPRINT.md` §8.3). If PROGRESS has no verified Linux FreeCAD 1.1.x entry, **stop and ask** before building. |
| Spec depth | detailed |
| Branch | `feature/F33-drawing-workspace` |
| Estimated size | L: 2 to 3 sessions. `/checkpoint` after step 4 and after step 7 |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F33`. Read `CLAUDE.md`, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, `docs/plan/DESIGN_SYSTEM.md`, then only the files in section 2. Do not open other feature files. **If `PROGRESS.md` → Environment facts has no verified Windows entry, stop and ask for chore CH-1 first.**

## 0. Facts found in the code (audit 2026-12-17, commit `e0164aa`)

Read these before designing anything. They are the starting point, not a wish list.

- **The engine exists (F24, ADR D-035).** Operations `create_drawing`, `add_view`, `add_dimension`, `export_drawing` (`cad_engine/schemas/drawing.py`). Views `front`, `top`, `right`, `isometric`. Standards `ISO`, `ASME` (template choice only). Sheets `A4`..`A0`. Scale is a ratio or `auto` (largest ISO 5455 scale that fits). Dimensions `length`, `diameter`, `position` (holes on Z only, top view only). Dimension values are re-measured three ways (drawing, part, plan). SVG and PDF are written by the app (`engineering/drawing_engine/svg.py`, `pdf.py`) because `TechDrawGui` export does not load headless. `TechDraw.writeDXFPage` works headless (D-035 spike) but no operation uses it.
- **Layout is fixed third-angle for both standards** (`engineering/drawing_engine/plan.py` docstring: "third-angle style sheet"). The sheet states no projection method and draws no projection symbol. An ISO reader (and Indian practice, IS/SP 46) assumes **first-angle**. This is a correctness defect for `standard: ISO` and is fixed in this feature.
- **Hidden lines are not drawn. Title block is minimal** (title, source and hash, scale, sheet). No sections, details, center marks, notes or general-tolerance field.
- **Position dimensions are not TechDraw objects** (TechDraw cannot dimension a circle center headless). They exist only in the app drawing model and the exports.
- **Only parts with a PartDesign Body can be planned**, because planning reads `inspect_document`, which needs a Body (F07 note). Primitive documents and geometry-only imports (F22) cannot be drawn today.
- **Reach is adapter-only.** No route, job kind, UI, project storage or agent intent. Exports go to `<workspace>/exports` and are never purged.
- **Version gate.** Drawing operations are `unsupported` below FreeCAD 1.1 (`MIN_DRAWING_VERSION`, D-042). The container image ships Debian FreeCAD 1.0.0, so drawings are refused there.
- **Cost.** Each step is one FreeCAD process. The flagship drawing needs 19 calls, about 6 s on Linux. Windows process start time is unmeasured (CH-1 measures it).
- **Route name collision.** `/api/v1/projects/{pid}/drawings` already exists and means *uploaded drawings for Drawing-to-CAD* (F25, C19). The service file `backend/app/services/drawings.py` is the intake service. New code must use other names (section 3).
- **Existing export pattern.** `backend/app/services/conversion.py` writes an export file plus a JSON sidecar under a per-document folder, id `art_<32 hex>`, checksum verified on download. Reuse the pattern.

### Spike results (Step 1, Linux, FreeCAD 1.1.4 Snap, bundled Python 3.12.3, 2026-12-22)

Scripts: `output/spike_f33/` (git-ignored; `spike.py`, `spike2.py`, `spike3.py`–`spike7.py`, `gen_bisect.py`, `names.py`). Windows not run (deferred, CH-1).

| # | Result | Evidence and consequence |
|---|---|---|
| S1 | **PARTIAL** | `DrawViewSection` recomputes headless; `getVisibleEdges()` returns 5 edges for a block cut through a blind hole. **No cut-face or hatch-area accessor exists** (only `CutSurfaceDisplay`, `FileHatchPattern`, `HatchScale`, `HatchRotation`, `HatchOffset`). Consequence: the runtime measures the cut face itself from the source solid (`Part` slice at the cut plane, then face area). `section_<id>_hatch_area` compares the app's drawn hatch with that measured area. Sections stay supported. |
| S2 | PASS | `DrawViewDetail` recomputes headless with readable edges (1 edge in the test, a weak geometry test; the real test needs better geometry). `AnchorPoint` is in **base-view 2D coordinates**, not world coordinates: a world anchor gave `Bnd_Box is void` and 0 edges. |
| S3 | PASS | `getHiddenEdges()` returns hidden edges headless (7 hidden, 4 visible on the front of a holed block). `HardHidden` and `SmoothHidden` are set through view properties. |
| S4 | INFO | `DrawProjGroup` places views headless. Enum values are `First angle`, `Third angle`, `Default` (**case matters**: `Third Angle` is refused). First angle: Top at y = -60 mm (below Front), Right at x = -115 mm (left of Front). **Decision: own placement** (as the spec expects), because layout overrides, collision checks and sections need it. ProjGroup is not used. |
| S5 | PASS | `EditableTexts` persist across `saveAs` and reopen (`title`, `drwno`). |
| S6 | PARTIAL | `DrawViewAnnotation` (notes) works headless. Center marks: `makeCenterLine(subNames, mode)` exists and needs 2 edges, 2 vertices or faces. **Tested 2026-12-23 (FreeCAD 1.1.4, headless): FAIL for holes.** Circles are refused in every mode. `makeCosmeticLine` works and survives a reopen, but its lines join the view's edges and widen its bounds. The app draws the center marks instead (D-048 addendum 4, accepted). |
| S7 | PASS with limits | `TechDraw.writeDXFPage` on a fresh page writes `LINE`, `CIRCLE`, `SPLINE`, `LWPOLYLINE` and **no `TEXT`** (no title block, as the FreeCAD docs say). Dimensions were not in the spike. `writeDXFView` also works. The crash below affects reopened documents. |
| S8 | not run | Record only, per the spec. |
| S9 | not measured | The spike's wall time means nothing. Measure the flagship in Step 3. |

**Defect found (not in the spec, open issue):** a saved FreeCAD file with a TechDraw view named `detA` or `dA` (names ending in an uppercase `A`) **segfaults (SIGSEGV) at process exit** after reopen, and one run crashed during generation. `view_detA`, `detX` and `x` did not crash in one run each; a `detA` file in the first spike reopened without a visible crash. Cause not isolated. **Rule for F33:** name every TechDraw object `view_<id>` (as F24 does), and never trust the FreeCAD exit code: read the saved file back and verify it. Tests reopen in a fresh process and check the output, not the exit code.

**Stop rule:** S1 and S2 pass for edges, so section and detail views stay supported on Linux. No capability row becomes `unsupported` on this OS.

**Approved decisions (owner, 2026-12-22)**

- **D-S1 (hatch check, independent):** the runtime measures the cut face with `Part` from the source solid (slice at the cut plane, then face area). This is the *expected* area, from the model. The *drawn* area is read back from the saved SVG (hatch path geometry) of the output. The check compares the two. Never compare a value with itself.
- **D-S7 (naming):** every TechDraw object is named `view_<id>` (`^view_[a-z][a-z0-9_]{0,31}$`, the pattern is one constant in the drawing engine). The engine refuses any other name before calling FreeCAD (`INVALID_PARAMETERS`, reason `bad_object_name`, reported at `details.problems[].reason` by codebase convention; see D-046 addendum 4). Outputs are verified by reading them back; the FreeCAD exit code is never evidence.
- **Protocol:** C13 does not change for this (naming is an engine guard, not a request field), so no ADR is needed for the crash note. It is recorded as an Open issue in PROGRESS.

**Repro key lines (`output/spike_f33/names.py` is git-ignored; these lines reproduce the crash):**

```python
doc = FreeCAD.newDocument("c")                       # any document name
src = doc.addObject("Part::Feature", "Block"); src.Shape = Part.makeBox(40, 30, 20)
page = doc.addObject("TechDraw::DrawPage", "Page")
tmpl = doc.addObject("TechDraw::DrawSVGTemplate", "Tmpl"); tmpl.Template = "tmpl.svg"; page.Template = tmpl
front = doc.addObject("TechDraw::DrawViewPart", "front"); front.Source = [src]; front.Direction = Vector(0, -1, 0)
front.ScaleType = "Custom"; front.Scale = 1.0; page.addView(front); doc.recompute()
det = doc.addObject("TechDraw::DrawViewDetail", "detA")   # <- crashing name; "view_detA", "detX", "x" did not crash
det.BaseView = front; det.AnchorPoint = Vector(0, 0, 0); det.Radius = 8; det.ScaleType = "Custom"; det.Scale = 4.0
page.addView(det); doc.recompute()
doc.saveAs("n.FCStd"); FreeCAD.closeDocument(doc.Name)
FreeCAD.openDocument("n.FCStd")                       # SIGSEGV at process exit (exit 139 / 1)
```

Observed: `detA` and `dA` crashed in every run; `view_detA`, `detX`, `x` did not crash in one run each. The first spike also reopened a `detA` file without a visible crash, so the trigger is intermittent. Cause not isolated.

## 1. Goal

An engineer opens a part in a project, chooses a standard, projection method and sheet, and gets a **genuine engineering drawing**: views projected from the part's B-rep by TechDraw (never a screenshot of the 3D model), dimensions re-measured against the model, section and detail views where the part needs them, a filled title block, a preview, layout editing, a native FreeCAD drawing saved as a revision, and PDF, SVG and DXF exports. Every number on the sheet is either measured from the model or typed by a person. Nothing is invented.

### User workflow (the 14 steps)

| # | Step | Where it happens |
|---|---|---|
| 1 | Open CAD project | Projects → project → Documents (exists) |
| 2 | Select a 3D object | Document page: part document + revision (head by default). "Create drawing" button |
| 3 | Select drawing standard | Wizard: ISO or ASME. ISO offers first-angle (default) or third-angle; ASME is third-angle |
| 4 | Select sheet size | Wizard: ISO A4–A0 (ISO 5457); ASME A–D (ASME Y14.1) where a template exists. Orientation from the sheet list |
| 5 | Front, top and side views | Generated, placed by the projection method's arrangement |
| 6 | Isometric view | Optional, on by default, placed in the free quadrant, may use its own scale (labelled) |
| 7 | Dimensions | Automatic plan: overall sizes on two orthographic views, hole diameters with count (`4× Ø8` ISO, `4X Ø8` ASME), hole positions, depths where a section shows them |
| 8 | Annotations | Center marks on holes, a notes block (units, general tolerance *if the user chose one*, free notes typed by the user) |
| 9 | Section and detail views | Proposed by rules (section 3, step 2.5), each with its reason. The user accepts or removes them |
| 10 | Title block | Generated ISO 7200-style fields. Values come from the user, the project or the model (scale, sheet, date) |
| 11 | Preview | SVG preview with pan and zoom, plus the verification checks |
| 12 | Edit layout | Move views (drag with snapping, or numeric x/y), change scale, toggle views, edit title fields and notes. Apply = regenerate as a new drawing revision |
| 13 | Save native drawing | `.FCStd` with a TechDraw page, stored as a project document of type `drawing`, with revisions linked to the source part revision |
| 14 | Export | PDF and SVG (vector, app-written and re-read), DXF (TechDraw writer, re-read), native `.FCStd` download |

## 2. Read first

- `engineering/drawing_engine/` (all modules) and `cad_engine/schemas/drawing.py`
- `cad_engine/runtime/freecad_runtime.py`: the drawing block (`_op_create_drawing` about line 2790, `_op_add_view` 2879, `_op_add_dimension` 3057, `_op_export_drawing` 3170, template lookup about 2677, view directions about 2622)
- `cad_adapters/freecad/adapter.py` (capability rows, `auto_scale` resolution, version gate) and `cad_adapters/mock/drawing.py`
- `cad_engine/executor/primitives.py`: `_finish_export_drawing`
- `backend/app/services/conversion.py` (export pattern), `backend/app/services/documents.py`, `backend/app/jobs/runner.py`, `backend/app/jobs/queue.py`
- `backend/app/database/models.py`, latest migration `migrations/versions/0008_workflows.py`
- `backend/app/auth/permissions.py`, `backend/app/api/v1/documents.py`
- `apps/web/src/features/workspace/DocumentPage.tsx`, `apps/web/src/features/artifacts/`, `apps/web/src/services/api.ts`
- `tests/adapters/test_drawing_freecad.py`, `tests/unit/test_drawing_engine.py`, `tests/unit/test_drawing_adapters.py`, `tests/fixtures/drawings/`
- `docs/plan/DECISIONS.md` D-035, D-042. `docs/plan/CONTRACTS.md` C5, C8, C11, C12, C13, C14, C15

## 3. Build (in this order)

### Step 1. Spike, time-boxed (half a session), reported before building

Run on **both** the Linux FreeCAD 1.1.4 and the CH-1 Windows FreeCAD 1.1.x (deferred: Linux-only for now, see PROGRESS Open issues; Linux acceptance is mandatory). Scripts go in `output/spike_f33/` (git-ignored). Record each answer in this file's section 0 under "Spike results" with the FreeCAD version and OS.

| # | Question | Pass means |
|---|---|---|
| S1 | Does `TechDraw::DrawViewSection` (base view, `SectionNormal`, `SectionOrigin`) recompute headless, and do its visible edges and the cut face geometry come back through `getVisibleEdges()` and the section face API? | Section geometry readable without GUI |
| S2 | Does `TechDraw::DrawViewDetail` (`AnchorPoint`, `Radius`, `Scale`) recompute headless with readable edges? | Detail geometry readable |
| S3 | Do hidden edges come back headless (`HardHidden` / `SmoothHidden` view properties and a hidden-edge accessor)? | Dashed lines can be drawn from real hidden geometry |
| S4 | Does a `DrawProjGroup` with `ProjectionType` `First angle` / `Third angle` place views headless, or is it simpler to place `DrawViewPart`s ourselves? | Decide: own placement (expected) or ProjGroup |
| S5 | Does a custom SVG template with `freecad:editable` fields load in `DrawSVGTemplate` headless, and do `EditableTexts` values persist after save and reopen? | Title block fields round-trip in the native file |
| S6 | Do `DrawViewAnnotation` (notes) and center marks / cosmetic lines exist headless? | Native notes and center marks possible, else exports only |
| S7 | Does `TechDraw.writeDXFPage` include views, dimensions and section hatching? What is missing (the FreeCAD docs say the SVG template, i.e. the title block, is not exported to DXF)? | DXF limits known and written down |
| S8 | Optional: can the GUI binary started offscreen (`QT_QPA_PLATFORM=offscreen freecad script.py` on Linux, hidden window on Windows) call `TechDrawGui.exportPageAsPdf`? | Record only. Do **not** adopt in F33 (see decision D below) |
| S9 | Wall time per process launch on Windows vs Linux, and for the full flagship drawing | Numbers for the NFR check |

**Stop rule:** if S1 or S2 fails on either OS, section or detail views become `unsupported` capability rows with a `reasons` entry on that platform, the wizard hides them there, and F33 continues without them. Record an Open issue. Do not work around TechDraw with home-made projection code.

### Step 2. Drawing model v2 (pure code, `engineering/drawing_engine/`)

1. `models.py`: add `Projection = Literal["first_angle", "third_angle"]`. `ASME` allows only `third_angle`. `ISO` allows both. **No default in the schema** (rule 5). The wizard pre-selects first-angle for ISO, and the request must carry the value. Add `SheetName` values `ANSI_A`..`ANSI_D`, offered only when the probe finds the template (or the generated template in step 5 covers them). Add `ViewKind = Literal["orthographic", "isometric", "section", "detail"]`.
2. `DrawingSpec` (new, versioned `drawing_spec_version: "1"`): source document and revision id, source sha256, standard, projection, sheet, scale (ratio or `auto`), views list (id, kind, direction for orthographic and isometric; for a section, `base_view`, `cut` as a plane through measured feature centres, and `label` letter; for a detail, `base_view`, `anchor` from a measured feature, `radius_mm`, `scale`, `label`), `show_hidden` per view, title block fields, notes, layout overrides (view id to sheet point). Serialisable, hashable (`spec_hash`, sha256 of canonical JSON).
3. `standards.py`: arrangement rules. First-angle (ISO 5456-2): top view **below** the front view, left-side view **to the right**. Third-angle: top **above**, right-side view to the right. Text style per standard (`4× Ø8` vs `4X Ø8`, decimal comma not used). Projection symbol geometry (truncated cone, both orientations, sized per ISO 5456-2 relative to text height).
4. `layout.py`: replace the fixed layout in `plan.py` (`layout_views` stays as a compatibility shim calling the new code with `third_angle`, so F24 tests keep passing). Places orthographic views by arrangement, isometric in the free quadrant, sections beside their base view along the cut direction, details near the base view. Applies user overrides. **Collision check**: every view's box (including its dimension stacks) must lie inside the drawing area (sheet minus frame and title block) and must not overlap another view's box. A violation is `INVALID_PARAMETERS` with `details.reason` `view_outside_sheet` or `views_overlap` and the view ids.
5. `proposals.py`: rules that **propose** views with a reason string, never add them silently:
   - Section A–A when the inspection reports a blind hole, a pocket, or a counterbore/countersink (anything whose depth no outer view shows). The cut plane passes through the centre of the first such feature, parallel to the front view.
   - Detail view when a feature's smallest projected size at the sheet scale is under 2 mm (configurable): anchor at that feature, scale the smallest standard enlargement (ratio relative to the REAL PART, ISO 5455, not to the parent view; drawn size = diameter x ratio; a Ø1.5 hole at 1:2 gives 5:1, drawn 7.5 mm) (2:1, 5:1, 10:1) that makes it at least 5 mm.
   - Hidden lines on by default for orthographic views of parts with internal features **unless** a section covers them (ISO practice). The user can toggle.
6. `titleblock.py`: ISO 7200 field set: title, drawing number, revision, legal owner (project or organization name), creator (user display name), approved by (empty unless typed), date of issue (date of the drawing revision, UTC), scale (computed), sheet (`1/1`), projection symbol, standard, units (`mm`), general tolerance (**user-chosen** from a list such as `ISO 2768-m`, or `Not specified`), material (`Not specified` until F44 assigns one), source part name, revision number and short sha256, and the footer `Generated by Agentic CAD Studio. Check before release.`. Generates (a) the title block geometry for SVG and PDF, (b) a TechDraw SVG template with `freecad:editable` fields for every supported sheet, so the native drawing and the exports carry the same block (S5).
7. `plan.py`: extend the dimension plan. Overall height on the front or side view. Hole callouts grouped by equal diameter (`4× Ø8`) instead of one per hole. Hole positions from the lower-left corner of the view, as today. Depth of a blind hole on the section view. Holes on ±X/±Y faces when the inspection lists them (dimensioned on the view that shows them round). Never dimension the same feature twice across views.
8. `svg.py` and `pdf.py`: hidden edges dashed (ISO 128 line type 02), section hatch at 45° with a spacing that scales with view size, cutting-plane line with arrows and labels, detail circle with label and the detail view's scale note, center marks, notes block, projection symbol, generated title block. **PDF stays vector**: no raster images. Deterministic output: the only time value is the drawing revision date.
9. `verify.py`: new check ids (C14, section 5): `projection_arrangement`, `projection_symbol_present`, `views_inside_sheet`, `views_no_overlap`, `view_<id>_from_brep` (the view's edge count is above 0 and its geometry came from the TechDraw view of the `Source` shape), `section_<id>_hatch_area` (hatched area within 1 % of the cut face area measured in the runtime), `detail_<id>_scale_measured`, `titleblock_fields`, `pdf_vector_only`, `dxf_reread`.

### Step 3. Runtime and adapter (`cad_engine/`, `cad_adapters/`)

1. Schemas (`cad_engine/schemas/drawing.py`, strict, nothing defaulted): extend `create_drawing` with `projection` and `template` (the generated template path is chosen by the adapter, never by the caller). Extend `add_view` with `show_hidden: bool` (required). New operations `add_section_view` (base view id, cut plane given as a measured feature reference plus axis, label), `add_detail_view` (base view id, anchor feature reference, radius, scale, label), `add_annotation` (kind `note` or `center_marks`, text for notes, view id for center marks), `set_title_block` (field map, validated against the field list). `export_drawing` formats become `SVG`, `PDF`, `DXF`.
2. Runtime handlers in `freecad_runtime.py`, in the drawing block, following the existing patterns (Y-down conversion, unscaled view units, vertex index used only internally): `_op_add_section_view`, `_op_add_detail_view`, `_op_add_annotation`, `_op_set_title_block`, and DXF in the read-only export path (the runtime writes DXF to the run directory with `TechDraw.writeDXFPage`; the app copies it and re-reads it).
3. **Drawable sources beyond PartDesign Bodies**: planning reads a new read-only runtime op `inspect_shape` (solid count, bounding box, holes from the F22 recognizer when present) so primitives and geometry-only imports can be drawn. Bodies keep using `inspect_document`. A source with more than one solid is refused with `INVALID_PARAMETERS` (`details.reason: multi_solid`), not merged.
4. Adapter: capability rows `add_section_view`, `add_detail_view`, `add_annotation`, `set_title_block` from the probe (spike results decide); features `drawing_sections`, `drawing_details`, `drawing_hidden_lines`, `drawing_dxf` (bools); `formats.drawing_export` `["SVG","PDF","DXF"]` as probed. Version gate unchanged (1.1+).
5. Mock adapter: simulate the new ops from scripted inspections, run the same checks, write no file, `simulated: true`.
6. **Naming guard (D-S7).** `engineering/drawing_engine/` (or the runtime's name check, shared) refuses any TechDraw object name outside `^view_[a-z][a-z0-9_]{0,31}$` with `INVALID_PARAMETERS` and reason `bad_object_name` at `details.problems[].reason` (codebase convention for parameter errors; the earlier wording `details.reason` is superseded by D-046 addendum 4), before any FreeCAD process starts. Done in `ea34869` for `add_view`; `tests/unit/test_drawing_names.py`. Tests: (a) a saved file with `view_<id>` names reopens in a fresh process and reads back; (b) a non-conforming name (`detA`) fails the guard with the reason, and no process is started.
7. **Independent section hatch check (D-S1).** Expected cut-face area comes from `Part` in the runtime; the drawn hatch area is read back from the saved SVG. `section_<id>_hatch_area` passes only if the two agree within 1 %. A test feeds a deliberately wrong expected area and expects a fail.
8. **Acceptance: S6 center marks (explicit, not silent).** `makeCenterLine` on real FreeCAD with two edges (a hole). Pass: the center line is in the saved file and in the SVG. Fail: record as an Open issue and mark center marks `unsupported` on that platform. The gap is not silently dropped.
10. **Acceptance: `left` view (D-046 amendment).** The FreeCAD runtime maps `left` to a view direction, and the saved view is read back in a fresh process to confirm its direction and projected edges. Pass is the read-back, never the exit code. Only then does `left` join the C13 runtime literal (`RuntimeViewDirection`).
9. **Acceptance: S9 timing (explicit).** Measure one FreeCAD process launch and the flagship drawing wall time on Linux 1.1.4 and write both numbers into PROGRESS. The Windows number stays deferred (CH-1). A missing number is an open item, not a pass.

### Step 4. Drawing build service (pure orchestration, no web)

`engineering/drawing_engine/build.py` (or `backend/app/services/drawing_sheets.py` if it needs the database; keep the engine free of DB imports): `build_drawing(spec, adapter, store) -> DrawingResult`. Order: stage a copy of the source revision → `create_drawing` → views → sections → details → dimensions → annotations → title block → save → `export_drawing` SVG (for the preview) → verify everything → promote the drawing document as a new revision through the revision store. On any failed check the staged drawing is discarded and nothing is promoted. Exports (PDF, DXF) are produced on demand from a stored revision (step 6), never at build time, so a build has one artifact.

**Checkpoint here** (`/checkpoint`).

### Step 5. Persistence (migration `0009_drawing_sheets`)

- **BUILT 2026-12-23 (D-051).** `cad_documents.document_type` `VARCHAR(16)` NOT NULL default `'unknown'`, CHECK in `part | drawing | assembly | unknown`. Existing rows are `unknown` (owner, change a).
- `drawing_specs`: `id` (`drw_` prefix, new in C4), `project_id` FK, `document_id` FK → `cad_documents` (the drawing document), `revision_id` FK → `cad_revisions` (the drawing revision this spec produced, unique), `source_document_id` FK, `source_revision_id` FK, `source_sha256` CHAR(64), `standard`, `projection`, `sheet`, `scale_text`, `spec` JSON, `spec_hash` CHAR(64), `created_by`, `created_at`. Index `(project_id, source_document_id)`.
- `revision_links`: `id`, `project_id` FK, `revision_id` FK (the dependent revision, e.g. the drawing), `target_revision_id` FK (e.g. the part), `kind` (`drawing_of`, later `component_of`), `target_sha256`, `created_at`. Unique `(revision_id, target_revision_id, kind)`. Index on `target_revision_id` (where-used queries for F49).
- Downgrade drops both tables and the column. Run the migration on SQLite and, with `-m integration`, on PostgreSQL 16.

### Step 6. API (`backend/app/api/v1/drawing_sheets.py`, service `backend/app/services/drawing_sheets.py`)

**BUILT 2026-12-23:** options, create, sheet and preview (D-052, D-053); layout, export and rollback (D-054). Do not reuse `/drawings` (F25). All routes are project-scoped, authenticated, use the C11 envelope and the `Idempotency-Key` rules.

| Method | Path | Purpose | Permission | Result |
|---|---|---|---|---|
| GET | `/api/v1/projects/{pid}/documents/{name}/drawing-options` | Allowed standards, projections, sheets, scales, views and **proposed** sections and details with reasons, for this part revision and adapter | `document.read` | 200 options |
| POST | `/api/v1/projects/{pid}/documents/{name}/drawing-sheets` | Create a drawing document from part `name`. Body: `DrawingSpec` request (+ optional `drawing_name`, default `<name>_drw`) | `drawing.create` (new) | 202 `{job_id, drawing_name}` |
| GET | `/api/v1/projects/{pid}/documents/{drawing}/sheet` | The drawing model of a revision (`?revision=`): views, dimensions with values and sources, title block, notes, layout, checks | `document.read` | 200 |
| GET | `/api/v1/projects/{pid}/documents/{drawing}/sheet/preview.svg` | The stored preview SVG (`image/svg+xml`, `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; sandbox`) | `artifact.download` (D-052) | 200 |
| PUT | `/api/v1/projects/{pid}/documents/{drawing}/layout` | Apply a layout patch (positions, scale, view toggles, title fields, notes) to the head revision. Body carries `base_revision_id`; stale base is `CONFLICT` | `drawing.edit` (new) | 202 `{job_id}` |
| POST | `/api/v1/projects/{pid}/documents/{drawing}/export` | Existing route; for `document_type=drawing` it accepts `PDF`, `SVG`, `DXF`, `FCStd` | `document.download` | 200 `{export_id, download_url, sha256, size_bytes, checks, limits}` |

Errors: `DOCUMENT_NOT_FOUND` (404), `INVALID_PARAMETERS` (422, layout and spec reasons), `CAPABILITY_UNSUPPORTED` (422, e.g. sections on a platform where S1 failed), `CAD_VERSION_UNSUPPORTED` (503, FreeCAD below 1.1), `GEOMETRY_VALIDATION_FAILED` (422, a check failed, nothing promoted), `CONFLICT` (409, stale base revision or idempotency mismatch), `PERMISSION_DENIED` (403), `AUTHENTICATION_REQUIRED` (401), `EXPORT_FAILED` (500, re-read failed, nothing served).

Job kind `drawing_build` in `backend/app/jobs/runner.py`, with C10 events (`progress` per build stage). Regenerate `docs/openapi.json` and `apps/web/src/services/api-schema.ts`. Add `drawing.create` and `drawing.edit` to `permissions.py` (engineer, admin, owner). Audit kinds `drawing.created`, `drawing.layout_applied`, `drawing.exported`.

**Policy (C12 note, ADR):** a layout patch is a person's own edit, shown in full before Apply, not an AI plan. Apply counts as the approval. It always creates a new drawing revision and never changes a stored one.

### Step 7. Web (`apps/web/src/features/drawings/`)

Follow `DESIGN_SYSTEM.md`. Keyboard operable throughout.

1. `DrawingWizard.tsx`: from the part's Document page ("Create drawing"). Steps: revision → standard and projection (ISO first-angle preselected, shown with the symbol) → sheet and scale (`auto` or a standard ratio) → views (front, top, side, isometric checked; proposed sections and details listed with their reason, unchecked until the user checks them) → title block fields and general tolerance choice (`Not specified` is a valid, visible choice) → notes → Create. Shows the job's progress events.
2. `DrawingPreview.tsx`: renders `preview.svg` in a sandboxed `<img>` or `<object>` (never `innerHTML`), pan and zoom, a checks list (pass, warn, fail, unmeasured), and the dimension table with each value's source (`measured`, `feature_parameter`, `derived`).
3. `LayoutEditor.tsx`: drag view frames over the preview with a 5 mm snap, or edit x/y numerically (the keyboard path). Scale picker from the standard list, view toggles, title fields, notes. Client-side check for outside-sheet and overlap before Apply; the server re-checks. Apply sends the patch with `base_revision_id`.
4. Document page for `document_type=drawing`: preview instead of the 3D viewer. History, files and checks tabs reuse the artifact panel. Export menu: PDF, SVG, DXF, FCStd. Documents list shows a type chip and the source part link. A part's page lists its drawings (from `revision_links`).

**Checkpoint here** (`/checkpoint`).

### Step 8. Close-out

ADR (next free number after D-045), CONTRACTS bump (section 5), CODEMAP, capability matrix regenerated (`python scripts/gen_capability_matrix.py`), user guide section "Make a drawing", known-limitations update, PROGRESS.

## 4. Out of scope (do not build)

- GD&T, datums, feature control frames, tolerances on individual dimensions (needs tolerance data: F45 and F47)
- Assembly drawings, BOM tables, balloons, exploded views on sheets (F46, F47)
- Multiple sheets per drawing; dragging individual dimensions; company template upload (built-in generated templates only)
- An agent intent "make a drawing" (F39 adds drawing intents to the intent taxonomy)
- Drawing change-impact analyzer (F49). Raster exports (PNG, JPEG)
- Adopting the GUI-mode TechDraw export (S8 is recorded only)
- Fixing TechDraw on FreeCAD 1.0.x or changing the container's FreeCAD (decision for the user, D-042)

## 5. Contracts touched (one ADR, version bump, tests)

- **C4**: prefix `drw_`.
- **C5**: operations `add_section_view`, `add_detail_view`, `add_annotation`, `set_title_block`, `inspect_shape`; `create_drawing` gains `projection`; `add_view` gains `show_hidden`; `export_drawing` gains `DXF`.
- **C8**: features `drawing_sections`, `drawing_details`, `drawing_hidden_lines`, `drawing_dxf`; drawing export formats.
- **C11**: routes in step 6; drawing documents on the existing export route.
- **C12**: layout patch policy note. New drawing = `low`; layout apply = person's direct edit (new revision).
- **C13**: runtime ops for the new operations and DXF.
- **C14**: check ids in step 2.9.
- **C15**: drawing data v2 (views by kind, title block, notes, projection).
- **C22 (new)**: `DrawingSpec` v1 and `LayoutPatch` shapes.

## 6. Tests required

### Unit (no FreeCAD, `tests/unit/test_drawing_*.py`)

- Arrangements: first-angle puts top **below** front and left-side view **right** of front; third-angle puts top above and right-side view right. ISO + third-angle allowed, ASME + first-angle refused.
- Projection symbol present in SVG and PDF for both methods, correct orientation.
- Layout: outside-sheet and overlap detection with exact reasons; overrides applied; F24 layout shim unchanged (existing tests untouched and passing).
- Proposals: blind hole → section proposed with reason; through holes only → none; 1.5 mm hole at 1:2 → detail proposed at 5:1; hidden-line default off when a section covers the feature.
- Dimension plan: grouped hole callouts (`4× Ø8` ISO, `4X Ø8` ASME), no duplicate across views, side-face holes on the right view.
- Title block: all fields rendered; general tolerance `Not specified` when not chosen; no field invented.
- PDF contains **no image XObject** (`pdf_vector_only`), is deterministic for the same spec (byte-equal twice).
- `DrawingSpec` and `LayoutPatch` schemas: strict, missing projection refused, unknown fields refused, spec hash stable.
- Mock adapter: full build simulated, `simulated: true`, checks evaluated.

### Real FreeCAD (`-m freecad`, `tests/adapters/test_drawing_v2_freecad.py`), run on Linux **and** Windows

Each test inspects the result in a **fresh FreeCAD process** (reopen the saved `.FCStd`), not the process that wrote it.

1. Flagship plate (120 × 80 × 10, four Ø8 holes), ISO first-angle, A3, auto scale: front, top, left-side, isometric. Arrangement measured from view positions; dimensions 120, 80, 10, `4× Ø8`, positions 10/110/10/70 re-measured within 0.01 mm; projection symbol and title block fields present in the reopened page (`EditableTexts`).
2. Same part, ASME third-angle, ANSI B if the template exists (else A3 ASME): arrangement is third-angle.
3. Block with a blind hole Ø6 × 12 deep (built in the test through the existing ops): section A–A proposed and generated; hatch area equals the cut face area within 1 %; the depth dimension 12 is on the section view and re-measured.
4. Part with a Ø1.5 hole at 1:2: detail view at 5:1 generated; `detail_<id>_scale_measured` passes.
5. Hidden lines: part with an internal pocket, section off → hidden edge count above 0 and drawn dashed in SVG.
6. Primitive box (no Body) and a STEP-imported plate (F22, geometry-only): both drawable through `inspect_shape`; the plate's holes are dimensioned from recognition.
7. DXF export re-read by the app (D-048 addendum 1): entity counts above 0, and every planned dimension present as text or a DIMENSION measurement, except the hole position dimensions, which are omitted by declared rule because TechDraw's headless writer cannot write circle centres. The omitted ids are reported in `report.dxf_omitted` with the `DXF_OMITS_DIMENSIONS` warning. The check fails on any other missing dimension or any omission not derived from the plan. The title block is not in the DXF (per S7); the limits appear in `limits`.
8. Negative: a two-solid source is refused (`multi_solid`); a deliberately wrong `expected_mm` fails; a FreeCAD below 1.1 (or a probe that reports no TechDraw) answers `CAPABILITY_UNSUPPORTED` before any process starts.
9. Timing recorded for the flagship (Linux and Windows) into the PROGRESS row.

### API (`tests/api/test_drawing_sheets_api.py`, MockAdapter; one FreeCAD-marked flow)

Options, create (202, job events, revision created, `revision_links` row), sheet view, preview SVG headers, layout apply (new revision, stale base → 409, overlap → 422), export PDF/SVG/DXF/FCStd with checksum, roles (viewer cannot create; reviewer cannot edit), cross-organization `NOT_FOUND`, idempotent create replay, every new route in the all-routes auth test, `openapi.json` current. One `-m freecad` test runs the whole flow on real FreeCAD.

### Web (Vitest + Playwright)

Wizard state machine, layout editor snapping and numeric entry, client overlap check, preview rendering without `innerHTML`. Playwright on the real API with the stub adapter: wizard → preview → move a view → apply → export PDF download; axe light and dark; new screenshot baselines (wizard, preview, editor) at 1280 and 390 px.

### Security

Preview SVG served with the restrictive CSP and `nosniff`; title fields and notes containing markup are escaped in SVG and PDF (injection fixtures reused from `tests/security`); a layout patch cannot name a file path or template path.

## 7. Definition of done

- Spike results recorded in section 0 for Linux and Windows.
- Every test in section 6 passes. Existing tests do not regress (compare collected ids with `F32-done` or the latest tag).
- The 14-step workflow is demonstrated on **real FreeCAD on Windows** (CH-1 machine; deferred: Linux-only for now, see PROGRESS Open issues; Linux acceptance is mandatory), with the PDF opened and the dimension values read off it, and recorded in PROGRESS.
- The PDF is vector only; no part of the drawing comes from a screenshot or a mesh.
- The `examples/mounting_plate` example is run with the API server up (`python examples/mounting_plate/run.py --base-url ...`) and its result recorded in PROGRESS, before `/finish-feature` (owner condition, 2026-12-23).
- `ruff check .`, `ruff format --check .`, `tsc --noEmit` clean; `openapi.json`, `api-schema.ts` and the capability matrix regenerated.
- ADR, CONTRACTS (version bump, C22 new), CODEMAP, PROGRESS, user guide and known limitations updated. Committed and tagged `F33-done`.

## 8. Handoff

Closed 2026-12-24 on Linux with FreeCAD 1.1.4. **Not verified on Windows** (accepted by the owner).

**Evidence for the Definition of done**
- Spike results for Linux: section 0. Windows: not run.
- Gate on `f869b08`: without FreeCAD 2751 passed, 5 skipped (on `3955b7d`; after it only one web test and one FreeCAD test file changed; the 4 Ollama tests left out, as in CI); FreeCAD 287 passed, 1 skipped, one part at a time (drawings 105, adapters 130, API 22, the rest 30); Vitest 167; Playwright 122 of 122; web drawing flow on real FreeCAD 1 of 1. Ids of `F32-done`: only `test_more_than_sixteen_holes_are_listed_as_not_dimensioned` is gone (limit now 32, D-059).
- The 14 steps and `examples/mounting_plate` with the API server: done on `135eab4`; files in `output/f33_demo/run2/` (not in git). The wizard proposes no section for the plate; a section and a detail were made through the API. Values read off the PDF equal the input.
- PDF: vector only, check `pdf_vector_only`.
- Not as section 6 asks, decided by the owner: ASME on A4 to A0 instead of A to D; holes on side faces are listed as skipped, not dimensioned; the projection is a text label, not the graphic symbol; no Windows run.

**Timing.** Flagship with SVG, PDF and DXF: median 11.09 s on Linux (limit 30 s), 31 FreeCAD processes of about 0.18 s. Windows: not measured.

**Unsupported views.** None on Linux with FreeCAD 1.1. Below 1.1 every drawing operation is `unsupported`. Windows: unknown.

**What later features build on**
- Build: `engineering/drawing_engine/build.py` `build_drawing(spec, adapter, source)`; input `DrawingSpec` v1 and `LayoutPatch` (C22); layout `sheet_layout.layout_sheet`; proposals `propose_views`; checks `verify.py`.
- Storage: migration 0009, prefix `drw_`; spec, revision and link are saved in one transaction (D-051). A drawing is stale when its source part changed (F49).
- Routes: `drawing-options`, `drawing-sheets`, `{drawing}/sheet`, preview, `PUT {drawing}/layout`, `{drawing}/export`. Web: `apps/web/src/features/drawings/`.
- A stored drawing keeps its own rules (`hole_limit`, `layout_rules`); old drawings must keep loading (`tests/unit/test_drawing_model_v2.py`, `tests/fixtures/drawings/`).

**Gotchas**
- Name TechDraw objects `view_<id>`: names like `detA` made FreeCAD crash. Trust the file read back, never the exit code.
- FreeCAD's hidden lines include back edges that lie exactly under the outline.
- FreeCAD's own page of the FCStd is not a readable drawing (F33-NATIVE-LOOK); the PDF is the drawing.
- The Snap FreeCAD cannot read `/tmp`; work under `output/`. Register the adapter class, not one shared object, so that every job gets an empty workspace.

**Open (PROGRESS, Open issues):** crowded dimensions on complex parts, no GD&T, single sheet, one detail per view (F33-ONE-DETAIL), F33-NATIVE-LOOK, F33-SIDE-HOLES, F33-ASME-SHEETS, F33-ERROR-CODE, F33-INSP-1, F33-INSP-2, F33-HOLE-MERGE (CH-2), F33-CI-PARITY, CH-4.

## Non-functional requirements

| Requirement | Target | How it is checked |
|---|---|---|
| Correctness | Every dimension re-measured within 0.01 mm (C3); no invented field | Three-way checks; title block test |
| Genuineness | Views from TechDraw B-rep projection; vector PDF | `view_<id>_from_brep`, `pdf_vector_only` |
| Performance | Flagship drawing at most 30 s on Linux and 60 s on the CH-1 Windows machine (deferred: Linux-only for now, see PROGRESS Open issues) | Timed test; if over, record an Open issue pointing at F37 (batched runtime) |
| Determinism | Same spec and source revision give byte-equal SVG and PDF | Unit test |
| Safety | Source part never modified; failed checks promote nothing | Hash before and after; revision count unchanged on failure |
| Accessibility | Wizard and editor fully keyboard operable; axe clean | Playwright |
| Portability | Paths via `pathlib`; template paths resolved by the adapter | Windows run |

## Risks

| Risk | Likelihood | Handling |
|---|---|---|
| Section or detail views do not work headless on one OS | medium | Stop rule in step 1: capability row `unsupported` on that OS, UI hides it, feature still ships |
| FreeCAD process start is slow on Windows (19+ calls per drawing) | medium | Measure (S9); NFR fallback to F37 batched runtime |
| Dimension clutter on real parts | high | Grouped callouts, one view per feature, a density warning above 25 dimensions; collision avoidance is later work |
| Template differences across FreeCAD versions | low | Generated templates (step 2.6) remove the dependency on shipped templates |
| First-angle/third-angle confusion | low | Explicit choice, symbol on sheet, arrangement test both ways |
