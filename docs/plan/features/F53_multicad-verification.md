# F53 — Multi-CAD verification: live Onshape

| | |
|---|---|
| Phase | 13 Live agent and desktop |
| Milestone | M13 |
| Depends on | F28 |
| Spec depth | outline |
| Branch | `feature/F53-multicad-verification` |
| Estimated size | M (1 to 2 sessions); BLOCKED until an Onshape account exists; may be SKIPPED |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F53` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** The Onshape adapter has never made a live call (F28, L-14). With an account, run the live tests and parity report, correct request shapes, and extend operations only where the public API documents them. SOLIDWORKS (F29) stays SKIPPED unless a licensed Windows machine appears.

**User workflow.**

1. Set credentials; run `-m onshape` and `scripts/onshape_parity.py`; fix and re-run.

## 2. Read first

- `cad_adapters/onshape/`
- `docs/plan/reports/F28_parity.md`
- ADR D-039

## 3. Build

### Functional requirements

- Live verification of every operation marked `limited`; corrected shapes; bounding box if an endpoint exists.

### Non-functional requirements

- API quota respected (annual call budget).

### Backend tasks

- Adapter fixes.

### Frontend tasks

- None.

### CAD integration tasks

- Onshape requests.

### Database changes

- None.

### API changes

- None.

## 4. Out of scope (do not build)

- FeatureScript generation.

## 5. Contracts touched

- C8 Onshape rows (ADR if changed).

## 6. Tests required

### Unit

- Updated fixtures from recorded live answers (secrets removed).

### Integration

- `-m onshape` live suite.

### End to end

- Flagship up to the first unsupported operation, live.

### Acceptance criteria

- Parity report regenerated from live calls; every `limited` row verified or downgraded.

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

Estimated complexity: **M (1 to 2 sessions); BLOCKED until an Onshape account exists; may be SKIPPED**.

| Risk | Handling |
|---|---|
| No account | Feature stays BLOCKED or SKIPPED; nothing else depends on it. |
