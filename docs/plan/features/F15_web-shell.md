# F15 — Web app shell and Claude-style design system

| | |
|---|---|
| Phase | 4 Interface |
| Depends on | F14 |
| Spec depth | detailed |
| Branch | `feature/F15-web-shell` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F15`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Create the React + TypeScript app with the design system from DESIGN_SYSTEM.md: tokens, light and dark themes, primitives and the three-column shell.

## 2. Read first

- `docs/plan/DESIGN_SYSTEM.md` (all of it)
- `docs/openapi.json`
- `docs/plan/CODEMAP.md`

## 3. Build

- `apps/web` with Vite, React and strict TypeScript. State management kept small.
- Tokens from DESIGN_SYSTEM §2 as CSS variables; light, dark, system and a manual toggle persisted per user.
- Self-hosted fonts via `@fontsource` (Source Serif 4, Inter, JetBrains Mono) with fallback stacks.
- Primitives: Button, IconButton, TextArea, Chip, Card, Dialog, Menu, Tooltip, Toast, Tabs, Skeleton, ResizeHandle.
- Shell: sidebar (collapsible), conversation column (max 768 px), artifact panel (resizable, closes with Esc), responsive behavior per §9.
- Routing, an API client generated from `docs/openapi.json`, login and register screens in the same style.
- Empty state with serif greeting and suggestion chips; the product wordmark is plain text, no Claude or Anthropic marks.

## 4. Out of scope (do not build)

- Chat behavior (F16)
- 3D viewer (F17)
- Project and settings screens beyond the shell (F18)

## 5. Contracts touched

Consumes the OpenAPI schema from F12.

## 6. Tests required

- Vitest and Testing Library for primitives (focus, keyboard, ARIA)
- Playwright smoke: sign in, shell renders, theme toggle, panel opens and closes with Esc
- axe accessibility check on the shell in light and dark
- Playwright screenshots of the shell in light, dark and 390 px width stored as baselines

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] DESIGN_SYSTEM §12 checklist completed and recorded
- [ ] No external CDN is used at runtime (fonts and assets are local)
- [ ] Token and component list documented in CODEMAP
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Folder structure and naming rules for components
- How to run the web app against the API
- Screenshot baseline workflow

_Not yet written._
