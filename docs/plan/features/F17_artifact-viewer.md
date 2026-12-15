# F17 — Artifact panel and 3D viewer

| | |
|---|---|
| Phase | 4 Interface |
| Depends on | F16 |
| Spec depth | detailed |
| Branch | `feature/F17-artifact-viewer` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F17`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Show what was made: preview mesh in a 3D viewer, feature tree, checks, files and history in the right-hand artifact panel.

## 2. Read first

- `docs/plan/DESIGN_SYSTEM.md` §5–§6
- `docs/plan/CONTRACTS.md` C14, C15
- `docs/plan/CODEMAP.md` (adapter export, artifacts route)

## 3. Build

- Backend: derive a preview mesh from the FreeCAD runtime (tessellate to a glTF/GLB or STL converted to GLB) as a separate artifact. `GET /artifacts/{id}/preview`. The native file remains the source of truth.
- Viewer: Three.js with orbit, pan, zoom, fit, wireframe toggle, perspective/orthographic toggle, bounding-box dimension overlay. Label: 'Preview mesh — the editable model is the native file.'
- Tabs: Preview, Feature tree (from `inspect_document`), Checks (validation report), Files (native, STEP, downloads), History (revisions).
- Panel opens automatically when a result exists; resizable; closes with Esc.
- Text alternative: dimensions and checks are readable without the viewer.

## 4. Out of scope (do not build)

- Editing geometry in the viewer
- Measurement tools beyond the dimension overlay
- Drawing views (F24)

## 5. Contracts touched

Consumes C14 and C15. Adds the preview artifact type.

## 6. Tests required

- Backend: preview generated for the flagship plate; vertex bounds match the bounding box within tolerance
- Playwright: viewer renders (canvas non-blank), controls respond, tabs switch by keyboard
- The Files tab downloads the exported STEP
- Large-model guard: preview generation has a size limit and returns a clear error

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] DESIGN_SYSTEM §12 checklist completed (light and dark baselines for all five tabs, contrast via axe, keyboard-only tab/viewer/Files/Esc run, 1280/1024/390 px, empty/loading/error states, copy and provenance language)
- [x] Viewer works offline (no CDN): three.js is bundled in a lazy chunk; `dist` holds no CDN address
- [x] Preview artifacts recorded with checksums (sha256 and size in the artifact record, checked on every serve)
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Preview generation entry point and formats
- Viewer component API
- Known mesh-size limits

- **Preview generation:** runtime op `export_preview` (`cad_engine/runtime/freecad_runtime.py`: `_export_preview`, `_glb_bytes`) <- `PrimitiveExecutor.export_preview(source, name, max_triangles=200000)` <- `FreeCADAdapter.export_document(target_format="GLB")`, called by `create_artifacts` when `capabilities.features["preview_mesh"]`. Output `<adapter workspace>/previews/<name>.glb`, copied to `<artifacts_dir>/<project>/<document>/<document>.glb`. Format: binary glTF 2.0, one mesh, flat normals, **mm and Z up** (`asset.extras`). Artifact kind `preview_mesh` with `source_artifact_id`, `bounds_mm`, `triangle_count`, sha256.
- **API:** `GET /projects/{pid}/requests/{rid}/artifacts/{aid}/preview` (`aid` = preview or its source file); artifact views carry `preview_url`; report carries `inspection` {body, features}. ADR D-028, contracts 1.4.
- **Viewer component:** `<Viewer url sha256 onMeasured />` in `apps/web/src/features/artifacts/Viewer.tsx`, default export, load with `React.lazy`. It fetches with the bearer token (`requestBytes`), checks the SHA-256, and exposes `data-state` (`loading|ready|error|unsupported`), `data-camera`, `data-wireframe`, `data-dimensions`, `data-azimuth` on `[data-testid=viewer]`; canvas is `canvas.viewer__canvas` (`preserveDrawingBuffer`, transparent background, so painted pixels = model). Keys on the focused stage: arrows pan, Shift+arrows orbit, `+`/`-` zoom, `F` fit, `W` wireframe. Panel state: `useArtifacts` (`stores/artifacts.ts`).
- **Known mesh-size limits:** 200000 triangles (`PREVIEW_MAX_TRIANGLES` in the runtime); over it the preview fails with `EXPORT_FAILED` / `details.reason=preview_too_large` and the run still completes with the note "No 3D preview: ...". Flagship plate: a few hundred triangles, about 25 kB. Linear deflection `max(0.002 x bbox diagonal, 0.01 mm)`.
- **Gotchas:** FreeCAD Snap cannot read `/tmp`, tests use `output/test_workspaces`. `MockAdapter` has no geometry: no preview, the panel says why. `tests/e2e/web_backend.py` uses `GeometryStubAdapter` (block mesh, not FreeCAD). Adding a new `.table-wrap` needs `tabIndex={0}` and a label, or axe fails when the panel narrows the column. Panel screenshot baselines use `maxDiffPixelRatio: 0.03`.
