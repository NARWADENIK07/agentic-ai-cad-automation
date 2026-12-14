# F20 — Desktop shell (Milestone M4)

| | |
|---|---|
| Phase | 4 Interface |
| Depends on | F19, F18 |
| Spec depth | outline |
| Branch | `feature/F20-desktop-shell` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F20`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M4 Hybrid.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

A PySide6 desktop application that hosts the same Claude-style UI and adds native capabilities: CAD connection status, local file dialogs, bridge control. Reaches Milestone M4.

## 2. Read first

- `docs/plan/DECISIONS.md` D-006
- `docs/plan/DESIGN_SYSTEM.md`
- `docs/plan/CODEMAP.md`

## 3. Build

- Confirm or revise D-006 with a short spike: QtWebEngine hosting the built web app. If it fails, record the fallback in an ADR.
- `apps/desktop`: main window hosting the web UI; native menu; tray icon with bridge status; CAD connection indicator.
- A secure JS ↔ Python channel limited to a small allowlist (open file dialog, reveal in folder, bridge status).
- Offline start: bundled fonts and assets, local model option shown clearly.
- Same account and project state as the web app.

## 4. Out of scope (do not build)

- Installer and auto-update (F31)
- Native-widget re-implementation of the UI

## 5. Contracts touched

Adds the desktop channel allowlist (log in CONTRACTS).

## 6. Tests required

- Launch smoke test: window opens, UI loads, bridge status visible
- Channel allowlist: unlisted calls are rejected
- Flagship flow completes in the desktop shell against FreeCAD (marker `freecad`)
- Screenshot parity with the web shell

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Milestone M4 recorded in PROGRESS.md
- [ ] D-006 updated to Accepted or superseded
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- How to run the desktop app in dev
- Channel allowlist

_Not yet written._
