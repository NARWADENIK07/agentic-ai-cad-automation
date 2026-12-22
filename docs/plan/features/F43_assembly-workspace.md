# F43 — Assembly workspace

| | |
|---|---|
| Phase | 11 Assemblies and product data |
| Milestone | M11 |
| Depends on | F32, F23, F18 |
| Spec depth | outline |
| Branch | `feature/F43-assembly-workspace` |
| Estimated size | XL (3 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F43` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** Assemblies work only inside the adapter (F23) and validation could pass an unsolved assembly (fixed in F32). Store assemblies as project documents and create them from part revisions through the API, the web app and the agent, with joint vocabulary v2.

**User workflow.**

1. New assembly → pick part revisions → ground one.
2. Add joints by picking faces in the 3D viewer (picked faces become geometric criteria) or by chat.
3. Solve; independent joint-face measurement and interference check.
4. Save revision; parts know where they are used.

## 2. Read first

- `engineering/assembly_engine/`
- `cad_ir/models/assembly.py`
- `cad_runtime/` assembly code
- `apps/web/src/features/artifacts/Viewer.tsx`
- CONTRACTS C6 (0.2), C12, C14, C15
- ADR D-034 and the F32 ADR

## 3. Build

### Functional requirements

- AssemblyIR stored per revision; `revision_links` of kind `component_of`.
- Joints v2: cylindrical (concentric), distance offset, angle; references by cylinder axis, edge, planar face.
- Viewer face picking: preview mesh carries a face map; the pick becomes a criteria reference, never a name.
- Agent intents `create_assembly`, `add_component`, `add_joint` using `assembly_plan_risk`.

### Non-functional requirements

- Validation never trusts the solver (D-034, F32).
- Per-component colours in the preview.

### Backend tasks

- Assembly service, job kind `assembly_build`, where-used queries.

### Frontend tasks

- Assembly tree, component picker, joint editor, viewer selection mode.

### CAD integration tasks

- GLB face map export; selection-to-criteria mapping; joint v2 handlers.

### Database changes

- None new (design_ir and revision_links).

### API changes

- `POST /projects/{pid}/assemblies` (202).
- `GET /projects/{pid}/documents/{asm}/assembly`.
- `GET /projects/{pid}/documents/{name}/where-used`.

## 4. Out of scope (do not build)

- Modifying existing assemblies (F47); BOM and exploded views (F46).

## 5. Contracts touched

- C6 0.2 additions; C11 routes; C14 check ids; C15 assembly data (ADR).

## 6. Tests required

### Unit

- Criteria from picks; IR translation for joints v2; risk rules.

### Integration

- Real FreeCAD: two-part example, plate + bracket + shaft with a cylindrical joint; a deliberately wrong joint is caught.

### End to end

- Browser: build a three-component assembly by picking faces; same from chat; on Windows.

### Acceptance criteria

- A three-component assembly built from the UI and from chat on Windows FreeCAD; validation catches the wrong-joint case.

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

Estimated complexity: **XL (3 sessions)**.

| Risk | Handling |
|---|---|
| Face picking accuracy on small faces | Highlight on hover and confirm the picked face's measured description. |
