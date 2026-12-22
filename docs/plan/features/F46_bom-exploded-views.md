# F46 — Bill of materials and exploded views

| | |
|---|---|
| Phase | 11 Assemblies and product data |
| Milestone | M11 |
| Depends on | F43, F44 |
| Spec depth | outline |
| Branch | `feature/F46-bom-exploded-views` |
| Estimated size | M to L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F46` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** MecAgent demonstrates BOM from an assembly and exploded views. Generate a BOM from stored assemblies and exploded presentations for viewing and for assembly drawings.

**User workflow.**

1. Open an assembly → BOM tab: rows with quantity, material, mass; export CSV or XLSX.
2. Create an exploded view; see it in the viewer; use it in an assembly drawing (F47).

## 2. Read first

- F43 assembly service
- F44 material tables
- `cad_runtime/` assembly code

## 3. Build

### Functional requirements

- BOM rows: item, part, revision, quantity, material, mass, notes; nested sub-assemblies flattened with indentation.
- Snapshot stored per assembly revision; export CSV and XLSX.
- Exploded view: FreeCAD Assembly exploded view if the spike shows it works headless, else app-computed offsets along joint axes stored as presentation data.

### Non-functional requirements

- BOM totals reproducible from the AssemblyIR alone.

### Backend tasks

- BOM builder (pure); exploded-view service; job kind `exploded_view`.

### Frontend tasks

- BOM tab; exploded slider in the viewer.

### CAD integration tasks

- Exploded view creation and preview export.

### Database changes

- `bom_snapshots` (id `bom_`, project_id, assembly_revision_id FK unique, rows JSON, totals JSON, hash, created_at).

### API changes

- `GET /projects/{pid}/documents/{asm}/bom` (+ `?format=csv|xlsx`).
- `POST /projects/{pid}/documents/{asm}/exploded-views` (202).

## 4. Out of scope (do not build)

- Purchased-part catalogues; ERP export.

## 5. Contracts touched

- C4 prefix `bom_`; C11 routes; C15 presentation data (ADR).

## 6. Tests required

### Unit

- Quantities with repeated components; mass sums; XLSX writer output.

### Integration

- Real FreeCAD: exploded positions do not overlap; BOM equals inspection.

### End to end

- BOM export from the browser; exploded view shown.

### Acceptance criteria

- BOM of a reference assembly matches a hand count; exploded view built on Windows.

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
| Exploded view API differs by FreeCAD version | App-computed fallback. |
