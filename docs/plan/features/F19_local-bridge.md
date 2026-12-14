# F19 — Local CAD bridge

| | |
|---|---|
| Phase | 4 Interface |
| Depends on | F14, F13 |
| Spec depth | outline |
| Branch | `feature/F19-local-bridge` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F19`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Let the hosted backend and web UI drive CAD on the user's own workstation through an authenticated, scoped, outbound-initiated bridge. Never expose an unauthenticated local port.

## 2. Read first

- `docs/plan/CONTRACTS.md` C7, C11
- `docs/plan/CODEMAP.md`
- Security notes in `docs/plan/DECISIONS.md`

## 3. Build

- Bridge process that registers with the backend by pairing code, then holds an authenticated outbound connection (WebSocket).
- Short-lived scoped credentials bound to user, project, session and document. Revocation supported.
- Allowlisted message types only, schema-validated; operations execute through the same adapter layer.
- Any local listener binds to loopback and requires a token. No LAN exposure.
- Connection status and session list in the API.

## 4. Out of scope (do not build)

- Desktop UI shell (F20)
- Remote CAD workers in the cloud

## 5. Contracts touched

Adds a bridge message schema (log in CONTRACTS).

## 6. Tests required

- Pairing succeeds once; a reused or expired code fails
- A message outside the allowlist is rejected and audited
- A revoked token disconnects the bridge
- A request for another user's document is denied
- Port scan test: no listener reachable from a non-loopback address

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Security review notes added to DECISIONS.md
- [ ] Bridge protocol documented in CONTRACTS
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Pairing flow and token lifetimes
- Message schema

_Not yet written._
