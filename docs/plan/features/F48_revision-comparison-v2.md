# F48 — Revision comparison v2

| | |
|---|---|
| Phase | 12 Change and automation |
| Milestone | M12 |
| Depends on | F39, F33, F17 |
| Spec depth | outline |
| Branch | `feature/F48-revision-comparison-v2` |
| Estimated size | M to L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F48` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** The diff today compares validation checks and file facts; parameter values are not stored per revision (F18 row). Compare parameters (from the stored IR), geometry (volume, bounding box, face classes, a symmetric-difference solid shown in colour) and drawings (dimension table and visual overlay).

**User workflow.**

1. Pick two revisions → choose Parameters, Geometry or Drawing.
2. Geometry diff runs as a job and shows added and removed material in the viewer.

## 2. Read first

- `backend/app/services/documents.py` (diff)
- `apps/web/src/features/workspace/DocumentPage.tsx`
- F33 drawing model

## 3. Build

### Functional requirements

- Parameter diff from `design_ir`.
- Geometry diff computed in FreeCAD (boolean differences) with preview meshes coloured added/removed.
- Drawing diff: dimension table changes and an SVG overlay.

### Non-functional requirements

- Diff results cached as artifacts keyed by both revision hashes.

### Backend tasks

- Diff service and job kind `geometry_diff`.

### Frontend tasks

- Compare view with three modes.

### CAD integration tasks

- Boolean difference and preview export.

### Database changes

- None (artifacts).

### API changes

- `GET .../revisions/diff?mode=parameters|geometry|drawing` (geometry returns a job when not cached).

## 4. Out of scope (do not build)

- Comparing across different CAD systems.

## 5. Contracts touched

- C11 diff modes (ADR).

## 6. Tests required

### Unit

- Parameter diff; overlay generation.

### Integration

- Real FreeCAD: hole added between revisions shows as removed material with the right volume.

### End to end

- Browser compare in all three modes.

### Acceptance criteria

- Volumes of added and removed material match the measured revision difference within tolerance.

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

Estimated complexity: **M to L (2 sessions)**.

| Risk | Handling |
|---|---|
| Boolean failures on complex parts | Report `unmeasured`, never a fake zero. |
