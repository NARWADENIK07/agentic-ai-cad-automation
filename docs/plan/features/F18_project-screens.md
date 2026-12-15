# F18 — Project, document, revision, job and settings screens (Milestone M3)

| | |
|---|---|
| Phase | 4 Interface |
| Depends on | F17 |
| Spec depth | detailed |
| Branch | `feature/F18-project-screens` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F18`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M3 Web product.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

Complete the web product: dashboard, project and document browser, revision browser with diff and rollback, jobs with logs, settings and diagnostics, audit viewer, organization members. Reaches Milestone M3.

Inspection result (2026-12-15): the API does **not** yet serve several of these screens. Missing: revision diff, rollback, audit log read, member management, role in project view, environment (doctor) results. F18 therefore adds a small, additive backend slice (ADR D-029, contracts 1.5 notes only, no shape broken) before the screens. Standalone "promote" has no API: promotion happens only through an approved request (F10 staging). The UI says so and links to the request; it does not invent a promote route.

## 2. Read first

- `docs/plan/DESIGN_SYSTEM.md`, `docs/plan/CODEMAP.md`, `docs/plan/CONTRACTS.md` (C2, C9, C10, C11)
- `docs/openapi.json` (regenerate with `python scripts/export_openapi.py` and `npm run gen:api`)
- Backend: `backend/app/auth/permissions.py`, `services/documents.py`, `services/jobs.py`, `repositories/revision_store.py`, `api/v1/system.py`
- Web: `apps/web/src/app/App.tsx`, `components/shell/Sidebar.tsx`, `services/api.ts`, `features/artifacts/Tabs.tsx` (HistoryTab), `e2e/support.ts`

## 3. Build

### 3a. Backend slice (first, with tests in `tests/api`)

- Actions in `permissions.py`: `document.rollback` (engineer and up), `audit.read` (reviewer and up), `member.read` (all roles), `member.manage` (admin, owner). Viewer and reviewer get no destructive action.
- `GET /projects/{pid}/documents/{name}/revisions/diff?from=&to=`: compares revision metadata and the stored validation reports (checks, measurements, sizes, operation ids). Parameter-level diff only where stored data contains parameters; otherwise the response says `parameters: "not_recorded"`. No live CAD call.
- `POST /projects/{pid}/documents/{name}/revisions/{rev}/rollback`: body `{confirm_name}` must equal the document name; uses `DbRevisionStore.rollback_to`; creates a new revision (history is never rewritten); audited; `Idempotency-Key` supported.
- `GET /projects/{pid}/audit`: filters `kind`, `actor`, `request_id`, `since`, `until`; paginated; redacted data only (no paths, no secrets).
- `GET /organization`, `POST /organization/members` (`{email, role}`, user must already exist), `PATCH /organization/members/{user_id}` (`{role}`); the last owner cannot be demoted. No invites, e-mail or password reset (F14 issue stays open).
- Project and document views gain `role` (the caller's role) so the UI can hide actions. The server still enforces every action.
- `GET /diagnostics/environment` (admin and owner): doctor-style checks (FreeCAD found and version, workspace writable, database). Paths shown only to this role.

### 3b. Screens (routes under `Shell`, all guarded)

| Route | Screen |
|---|---|
| `/dashboard` | Recent projects, recent documents, recent jobs (first 5 projects, client side), system health chip |
| `/projects`, `/projects/:pid` | Project list and create; project page with Documents, Jobs, Activity tabs; sidebar gets a project switcher (closes F16 issue) |
| `/projects/:pid/documents/:name` | Revision browser: list, revision chips, head marked, compare two revisions (diff view), download, **Roll back** (dialog, type document name) |
| `/projects/:pid/jobs`, `/projects/:pid/jobs/:jobId` | Live status (WebSocket via `followJob`), cancel with confirmation, event log with copy |
| `/projects/:pid/audit` | Audit viewer with filters, table, empty state |
| `/settings` | Tabs: Appearance, Adapters and capabilities, Model (Local or Cloud privacy indicator), Diagnostics (doctor), Organization (members) |

Each screen has loading, empty, error and live-update states and follows DESIGN_SYSTEM §8 copy ("Rolled back to r0002", "Cancelled").

### 3c. Role-based visibility

Viewer: reads only; no New project, Import, Roll back, Cancel, member controls. Reviewer: plus audit and approve elsewhere. Engineer: plus create, import, roll back, cancel. Admin and owner: plus members and environment diagnostics. Hidden actions are absent, not merely disabled; direct API calls still return `PERMISSION_DENIED`.

## 4. Out of scope (do not build)

- Knowledge base UI (F26), automation library UI (F27)
- Standalone promote of staged documents, invites, password reset, MFA, SSO, billing
- Live CAD re-inspection for the diff, cloud sync, project-level sharing

## 5. Contracts touched

Additive only, recorded in ADR D-029 and CONTRACTS version 1.5: new routes above, new actions, `role` field in project and document views. No existing shape changes.

## 6. Tests required

- Backend (`tests/api/test_project_screens_api.py`): diff, rollback (name confirmation, new revision, audited, forbidden for viewer and reviewer), audit filters and pagination, member add/role change/last-owner guard, cross-organization isolation on every new route, envelope check.
- Vitest: diff and filter helpers, role-to-visibility map.
- Playwright against the real API (MockAdapter, stub geometry): primary flow per screen; role visibility run as viewer, reviewer, engineer, admin; keyboard-only rollback; axe light and dark per screen; baselines light and dark at 1280, plus 1024 and 390 behaviour tests.
- Existing suites must not regress (Python 626 + 1 skipped, FreeCAD 74 + 1 skipped, Vitest 45, Playwright 57).

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] Milestone M3 recorded in PROGRESS.md
- [x] DESIGN_SYSTEM §12 checklist completed for each screen
- [x] ADR D-029, CONTRACTS 1.5 notes, openapi and `api-schema.ts` regenerated
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Screen map and routes
- Role-based visibility rules

Written 2026-12-15.

**Screen map and routes** (all inside `Shell`, all guarded by `RequireAuth`):

| Route | Component | Needs |
|---|---|---|
| `/dashboard` | `workspace/Dashboard.tsx` | reads projects, then documents and jobs of the 5 newest |
| `/projects` | `Projects.tsx` `ProjectsPage` | New project (engineer and up) |
| `/projects/:projectId` | `ProjectPage` | documents; Import (engineer and up); sub-nav Documents, Jobs, Activity (reviewer and up) |
| `/projects/:projectId/documents/:name` | `DocumentPage.tsx` | revisions, compare, Download, Roll back (engineer and up) |
| `/projects/:projectId/jobs`, `.../jobs/:jobId` | `Jobs.tsx` | list polls every 3 s while active; detail follows the WebSocket; Cancel (engineer and up) |
| `/projects/:projectId/audit` | `Audit.tsx` | reviewer and up; others see a plain refusal |
| `/settings` | `Settings.tsx` | tabs Appearance, CAD systems, Model, Diagnostics, Organization |

**Role visibility** (`features/workspace/model.ts` `can()`, mirrors `backend/app/auth/permissions.py`; controls are absent, not disabled; the server still enforces):
viewer reads and downloads only. Reviewer adds the audit log. Engineer adds create project, import, roll back, cancel job. Admin and owner add member changes and the environment report (paths and versions). The role comes from the project or document view (`role`), the settings page from `GET /organization`.

**Gotchas for later features**
- Refresh tokens are single use: Playwright tests must sign in afresh and must not re-seed `localStorage` on every navigation (`signInAs` in `screens.spec.ts`).
- Required query parameters answer 422 before the membership check; the F14 cross-organization test calls every project route with no input, so new routes make such parameters optional and validate after authorization.
- `GET /organization` uses the caller's first membership. A person invited into another organization still sees their own first one there, while project pages use the project's organization role.
- The revision diff cannot show parameter values (not stored per revision); F21 should store them and fill `parameters`.
- There is no promote route; promotion is the approval of a request.
- Chips on `.page` get a white fill so the warning color passes AA on the page background.
