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

- [ ] DESIGN_SYSTEM §12 checklist completed
- [ ] Viewer works offline (no CDN)
- [ ] Preview artifacts recorded with checksums
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Preview generation entry point and formats
- Viewer component API
- Known mesh-size limits

_Not yet written._
