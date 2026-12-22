# F47 — Assembly modification and assembly drawings

| | |
|---|---|
| Phase | 11 Assemblies and product data |
| Milestone | M11 |
| Depends on | F43, F46, F33, F45 |
| Spec depth | outline |
| Branch | `feature/F47-assembly-change-drawings` |
| Estimated size | XL (3 sessions; may split into assembly modification and drawings v3) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F47` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** Replace parts, re-link components to new revisions and change joints (high risk, explicit confirmation), and produce assembly drawings with a BOM table, balloons and an exploded isometric; add GD&T-lite to part drawings from user-specified tolerances (F45).

**User workflow.**

1. Replace a component or update it to a newer revision → impact report → explicit confirmation → new assembly revision.
2. Create an assembly drawing: views, exploded isometric, BOM table, balloons; title block as F33.
3. On part drawings, datums and feature control frames appear only where the user specified tolerances.

## 2. Read first

- F43, F46 services
- `engineering/drawing_engine/` (F33)
- ADR of F33

## 3. Build

### Functional requirements

- Assembly patch (replace component, re-link revision, change joint) with C12 `high` confirmation.
- Assembly drawing builder: BOM table, balloons tied to BOM items, exploded view.
- Datums and FCFs on part drawings from F45 tolerance data only.

### Non-functional requirements

- No tolerance or datum appears unless a person specified it.

### Backend tasks

- Assembly change service; drawing builder v3.

### Frontend tasks

- Assembly change dialog; drawing wizard options for assemblies.

### CAD integration tasks

- TechDraw views of assemblies; balloons and tables (native where headless allows, else exports, flagged).

### Database changes

- None new.

### API changes

- `POST /projects/{pid}/documents/{asm}/assembly-changes` (202); drawing-sheets accept assembly sources.

## 4. Out of scope (do not build)

- Tolerance stack-up analysis (backlog).

## 5. Contracts touched

- C12 assembly change rule implemented; C22 drawing spec v2 (ADR).

## 6. Tests required

### Unit

- Balloon-BOM consistency; patch rules.

### Integration

- Real FreeCAD: replace a part, re-validate joints; assembly drawing with BOM.

### End to end

- Browser: update a component revision; create an assembly drawing; export PDF.

### Acceptance criteria

- Reference assembly changed and drawn on Windows; balloons match BOM items.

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

Estimated complexity: **XL (3 sessions; may split into assembly modification and drawings v3)**.

| Risk | Handling |
|---|---|
| Balloon placement clutter | Simple radial placement first; manual move through the layout editor. |
