# F51 — Desktop app v2: Windows installer and bundled local server

| | |
|---|---|
| Phase | 13 Live agent and desktop |
| Milestone | M13 |
| Depends on | F20, F31 |
| Spec depth | outline |
| Branch | `feature/F51-desktop-v2` |
| Estimated size | L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F51` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** The desktop shell is a window around a server the user starts by hand, packaged for Linux only (F31). MecAgent ships a Windows desktop app that connects to the CAD session. Ship a Windows desktop app that installs per user, supervises the local backend, finds FreeCAD, and has settings and pairing screens.

**User workflow.**

1. Download and install (no admin rights).
2. First run: FreeCAD found or picked, version gate shown, model provider chosen.
3. Use the app; tray icon; logs folder; uninstall keeps data unless chosen.

## 2. Read first

- `apps/desktop/`
- `scripts/build_desktop.py`
- ADR D-031, D-043
- `docs/plan/security/KNOWN_LIMITATIONS.md` L-20, L-21

## 3. Build

### Functional requirements

- Per-user installer (PyInstaller one-folder plus an installer tool chosen at start; signing later).
- Backend supervised on loopback in local mode; health and restart.
- FreeCAD detection (registry, default paths, user pick) with the 1.1 gate.
- Settings screen and bridge pairing and device list (F19, F20 gaps).
- Content-Security-Policy and upload limit at the gateway (L-20).

### Non-functional requirements

- Clean Windows 11 VM: install to flagship result in under 10 minutes.
- Installer reproducible from CI.

### Backend tasks

- Local-mode startup profile.

### Frontend tasks

- Settings and pairing screens (shared with web).

### CAD integration tasks

- FreeCAD discovery on Windows.

### Database changes

- None.

### API changes

- None new (pairing routes exist).

## 4. Out of scope (do not build)

- Auto-update, macOS build, code signing certificate purchase.

## 5. Contracts touched

- C17 if the channel grows (ADR).

## 6. Tests required

### Unit

- Discovery logic; supervisor restart policy.

### Integration

- Windows CI job builds the installer; smoke test in a VM.

### End to end

- Manual checklist plus scripted smoke on a clean VM; parity screenshots on Windows.

### Acceptance criteria

- A clean Windows VM goes from installer to a validated flagship plate and an F33 drawing without a terminal.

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

Estimated complexity: **L (2 sessions)**.

| Risk | Handling |
|---|---|
| QtWebEngine size and antivirus false positives | One-folder build; document SmartScreen behaviour (MecAgent's own guide notes the same). |
| No licence chosen | A licence decision is a precondition for distributing installers (BLUEPRINT approval item). |
