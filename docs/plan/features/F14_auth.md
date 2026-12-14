# F14 — Authentication and authorization (Milestone M2)

| | |
|---|---|
| Phase | 3 Platform |
| Depends on | F13 |
| Spec depth | detailed |
| Branch | `feature/F14-auth` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F14`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M2 Platform.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

Real accounts, organizations, roles and server-side project authorization using vetted libraries. Reaches Milestone M2.

## 2. Read first

- `docs/plan/CONTRACTS.md` C2, C4, C11
- `docs/plan/CODEMAP.md` (actor dependency, repositories)
- Security guidance in the original SECURITY_DESIGN document if present in `docs/`

## 3. Build

- Registration, login, refresh, logout using a vetted library for password hashing and tokens. Do not write custom crypto or token formats.
- Organizations, memberships and roles (owner, admin, engineer, reviewer, viewer). Permissions are action-based and resource-scoped. A role never bypasses project membership.
- Replace the local-actor dependency with real authentication. Keep a clearly-marked single-user local mode for the desktop, reachable only on loopback.
- Authorization enforced in services and repositories, not only in routes.
- Audit events for sign-in, sign-out and permission denials.
- Rate limiting on auth routes.

## 4. Out of scope (do not build)

- SSO and enterprise identity (later)
- UI screens (F15)
- Bridge pairing (F19)

## 5. Contracts touched

Uses C2 (`AUTHENTICATION_REQUIRED`, `PERMISSION_DENIED`).

## 6. Tests required

- Two users in two organizations: every route enumerated from OpenAPI denies cross-project access
- Viewer cannot approve; reviewer can approve but not edit
- Expired and revoked tokens rejected
- Secrets and tokens never appear in logs
- Local mode refuses non-loopback connections

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Milestone M2 recorded in PROGRESS.md
- [ ] No route is reachable without authentication except health and auth
- [ ] Security notes added to DECISIONS.md
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Role-permission table
- How to create a user in dev and tests
- Local single-user mode rules

_Not yet written._
