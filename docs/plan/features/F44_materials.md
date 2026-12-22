# F44 — Materials and mass properties

| | |
|---|---|
| Phase | 11 Assemblies and product data |
| Milestone | M11 |
| Depends on | F07, F18 |
| Spec depth | outline |
| Branch | `feature/F44-materials` |
| Estimated size | M (1 to 2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F44` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** MecAgent applies materials to all parts in one request and updates mass. Add a cited material library, assignment to parts, the material written into the native file, and mass, centre of gravity and inertia from measured geometry.

**User workflow.**

1. Pick a material for a part (or say 'make all parts 6061-T6').
2. A new revision carries the material; inspection shows mass and centre of gravity.
3. Drawings (F33 title block) and BOMs (F46) show the material.

## 2. Read first

- `cad_adapters/freecad/adapter.py`
- `cad_runtime/` inspection code
- `engineering/drawing_engine/titleblock.py` (F33)

## 3. Build

### Functional requirements

- Built-in library (about 30 engineering materials) with density and key properties, each with a cited source and version.
- Organisation-specific materials.
- Assignment per part revision; FreeCAD material written (spike the FreeCAD 1.x material API).
- Mass = measured volume × density; CoG and inertia from FreeCAD.

### Non-functional requirements

- No property without a source; unknown stays `Not specified`.

### Backend tasks

- Material service, assignment as a person's direct edit (new revision) or an agent plan with approval.

### Frontend tasks

- Material picker on the document page; library page.

### CAD integration tasks

- Material write and read-back; mass properties in inspection.

### Database changes

- `materials` (id `mat_`, organization_id nullable for built-ins, name, designation, category, density_kg_m3, properties JSON, source_citation, version, created_at, deprecated_at).
- `material_assignments` (id, project_id, document_id, revision_id, material_id, assigned_by, assigned_at).

### API changes

- `GET /materials`, `POST /organization/materials` (admin).
- `PUT /projects/{pid}/documents/{name}/material` (202, new revision).

## 4. Out of scope (do not build)

- FEA, appearance rendering.

## 5. Contracts touched

- C4 prefix `mat_`; C15 mass properties (ADR).

## 6. Tests required

### Unit

- Mass computation; library validation (every entry sourced).

### Integration

- Real FreeCAD: material written and re-read; box mass within tolerance of the analytic value.

### End to end

- Assign a material in the browser; mass shown; drawing title block shows it.

### Acceptance criteria

- Mass of three reference parts matches hand calculation within C3 volume tolerance on Windows.

## 7. Definition of done

- Every test listed in section 6 passes; existing tests do not regress (collected test ids compared with the previous `Fxx-done` tag).
- Surface rule: the capability is reachable from the API and the web app (and the agent where section 3 says so). Engine-only reach needs an explicit line in section 4.
- Real acceptance: anything that touches CAD is proven on real FreeCAD on Linux **and** on the CH-1 Windows machine (deferred, unverified; Linux acceptance is mandatory, see PROGRESS Open issues), inspected in a fresh process. MockAdapter results never count as acceptance.
- `ruff check .`, `ruff format --check .` and (for web changes) `tsc --noEmit` are clean; `docs/openapi.json`, `apps/web/src/services/api-schema.ts` and the capability matrix are regenerated when they change.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets in logs; untrusted content stays data.
- ADR (if any contract or decision changed), CONTRACTS version bump, CODEMAP, PROGRESS (with evidence in the Tests column), user docs and known limitations updated; committed and tagged.

## 8. Handoff

Record in PROGRESS: evidence per platform (Linux, Windows), measured numbers named in section 6, open issues found, and which later features this unblocks.

## 9. Complexity and risks

Estimated complexity: **M (1 to 2 sessions)**.

| Risk | Handling |
|---|---|
| FreeCAD material API differences across 1.x | Probe and capability row; app-side mass still works. |
