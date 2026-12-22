# F34 — Drawing-to-CAD workspace

| | |
|---|---|
| Phase | 8 Product surface |
| Milestone | M8 |
| Depends on | F25, F18, F16 |
| Spec depth | outline |
| Branch | `feature/F34-drawing-intake-workspace` |
| Estimated size | M (1 to 2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F34` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** Drawing-to-CAD works over the API (F25) but the web attach menu is disabled and there is no confirmation card, so no user can reach it. Make the existing intake usable end to end in the browser without widening what it can read (mounting plates stay the only family until F42).

**User workflow.**

1. In chat, attach a PDF, PNG or JPEG drawing.
2. The intake runs as a job; the chat shows progress.
3. A confirmation card shows the drawing beside a list of extracted values, each with its source region, confidence and status.
4. The user confirms, edits or rejects each value and states the sheet unit when asked.
5. Remaining missing values become ordinary clarification questions; then the normal plan, approval, build and validation follow.

## 2. Read first

- `backend/app/services/drawings.py`
- `backend/app/api/v1/drawings.py`
- `engineering/drawing_intake/`
- `agent_core/graph/nodes/drawing.py`
- `apps/web/src/features/chat/`
- CONTRACTS C19
- ADR D-036
- `docs/plan/reports/F25_accuracy.md`

## 3. Build

### Functional requirements

- Enable the attach menu for PDF, PNG and JPEG within the existing size and pixel limits.
- Confirmation card: side-by-side source (page image with highlighted regions from the API's page fractions) and items; provenance chips `extracted`, `confirmed`, `user`; keyboard operable; one action per item (confirm, edit, reject).
- Sheet unit prompt reuses `set_sheet_unit`; a rejected value becomes missing and produces a clarification, never a default.
- Uploaded drawings are listed on the project page with their interpretation status; deletion and retention follow the project's `retention_days`.

### Non-functional requirements

- No `extracted` value reaches a plan unconfirmed, proven in the browser, not only in API tests.
- Text read from a drawing is rendered as plain text (never HTML).
- Card usable at 390 px width; axe clean in light and dark.

### Backend tasks

- Turn the existing `POST /projects/{pid}/drawings` (201, synchronous today) into a job (`drawing_intake` kind) with C10 progress events; keep a synchronous mode behind `?wait=true` for existing callers until the next major API version.
- Add `GET /projects/{pid}/drawings` (list with status), the only drawing route that does not exist yet, and set `retain_until` on stored files. Upload, get and source already exist (F25) and are reused.

### Frontend tasks

- `features/intake/ConfirmationCard.tsx`, `SourceViewer.tsx` (PDF page rendering with pdf.js in a lazy chunk; images natively), upload in `Composer.tsx`.
- Project page section 'Uploaded drawings'.

### CAD integration tasks

- None new. The build path is the existing plate flow.

### Database changes

- None. Uploaded files stay file-based (F55 moves them behind the storage interface).

### API changes

- `POST /projects/{pid}/drawings` changes from 201 to 202 with `job_id` (sync behind `?wait=true`). Existing and reused without change: `GET /drawings/{drawing_id}`, `GET /drawings/{drawing_id}/source`, `POST /requests/{request_id}/drawing-confirmations` (202).
- `GET /projects/{pid}/drawings` (paginated list): new.

## 4. Out of scope (do not build)

- New part families or reading dimension lines (F42).
- Vision model runs (F42).

## 5. Contracts touched

- C11: list route and 202 behavior (ADR).
- C10: `drawing_intake` job kind.

## 6. Tests required

### Unit

- Card state machine (confirm/edit/reject/unit) in Vitest.
- Job wrapper for intake; retention date computation.

### Integration

- API: upload → job → interpretation → confirmations → plan on MockAdapter; roles and cross-organization denial on the new list route.

### End to end

- Playwright on the real API: upload `tests/fixtures/drawing_intake/flagship_plate.pdf`, confirm all, answer the offset question, approve, see the revision.
- Real FreeCAD on Windows: the scanned fixture ends in a validated plate revision with 0 silent wrong values.

### Acceptance criteria

- A user who never used the API reaches a validated plate revision from a scanned PDF in the browser, and every value on the plan card shows `confirmed` or `user`.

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

Estimated complexity: **M (1 to 2 sessions)**. The existing F25 routes take the upload, read, source and confirmation work out of the backend; what remains is the list route and the job change. The size stays M because the confirmation card, the PDF viewer and the browser tests carry it.

| Risk | Handling |
|---|---|
| pdf.js bundle size | Lazy chunk; measured in the build report. |
| OCR slow on large scans on Windows | Job with progress; existing 40 MP cap. |
