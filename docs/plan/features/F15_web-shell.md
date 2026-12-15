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

- [x] DESIGN_SYSTEM §12 checklist completed and recorded (below)
- [x] No external CDN is used at runtime: fonts from `@fontsource` bundled in `dist/assets`; Playwright test `no request leaves the origin` passes; no `http(s)://` literal in `src` outside the generated schema
- [x] Token and component list documented in CODEMAP (`apps/web/src/styles/`, `components/ui/`, `components/shell/` rows)
- [x] Common DoD satisfied: ruff clean; `tsc --noEmit` strict clean; Vitest 24 passed; Playwright 15 passed; Python 619 passed + 1 skipped (non-FreeCAD), 72 passed + 1 skipped (FreeCAD); login errors show the C11 envelope message and correlation id; tokens never logged (session check logs only the error code); state files updated; committed

### DESIGN_SYSTEM §12 checklist (F15)

- [x] Light and dark screenshots (Playwright) captured and reviewed against §2 tokens: `apps/web/e2e/__screenshots__/screenshots.spec.ts/` (shell light/dark 1280, light/dark 390, panel open light 1280, login dark 1280)
- [x] Contrast: axe `color-contrast` (wcag2aa) passes on shell with panel and on sign-in, light and dark; focus ring is 2 px `--accent`, 2 px offset (`base.css`)
- [x] Keyboard-only: sign-in form, theme toggle, Menu, Tabs arrows, panel Esc with focus return, resize handle arrows, Dialog trap (Vitest + Playwright)
- [ ] 1280, 1024 and 390 px: 1280 and 390 have screenshots; 1024 (icon rail) is asserted by a test, no screenshot baseline
- [x] Error (sign-in failure), empty (sidebar, panel tabs, home), loading (skeleton while the session resumes) exist; streaming state belongs to F16
- [x] Copy follows §8 (sentence case, what happened and what to do)
- [x] Provenance and validation language: not applicable yet (no parameters or checks shown); F16/F17 must apply §6

## 8. Handoff

- **Run:** `cd apps/web && npm ci && npm run dev` (Node 22 at `~/.local/node/bin`; add it to `PATH`). Dev and preview servers proxy `/api` (and WebSocket) to `CADSTUDIO_API_URL`, default `http://127.0.0.1:8000`; the API has no CORS. Start the API with `CADSTUDIO_AUTH_MODE=required CADSTUDIO_AUTH_SECRET=<32+ chars> CADSTUDIO_REGISTRATION=open python -m uvicorn backend.app.api:app`. Verified live: register, sign in, reload keeps the session.
- **Folders:** `src/app` (routes), `src/components/ui` (primitives, `PascalCase.tsx`, exported from `index.ts`), `src/components/shell`, `src/features/<name>` (screens), `src/stores` (zustand, `useX`), `src/services` (`api.ts`, generated `api-schema.ts`), `src/styles` (tokens first). Tokens only, no raw colors outside `tokens.css`. Tests sit beside code (`*.test.ts(x)`); Playwright in `e2e/`.
- **Adding to the shell:** new routes go under the guarded `<Shell>` route in `app/App.tsx`. Fill the panel tabs in `ArtifactPanel.tsx`. `Home` takes `onSend`; F16 passes it and docks the composer after the first message. Panel state is `useLayout` (`openPanel`, `closePanel`); the sidebar auto-resets on breakpoint change.
- **API client:** `request(method, path, {body, idempotencyKey})` adds the bearer token, refreshes once on 401, throws `ApiError(status, code, message, retryable, correlationId)`. Auth response types are hand-written in `api.ts` (OpenAPI shows `dict`). F16 needs the WebSocket `/api/v1/ws/jobs/{id}`: send the token as the first message `{"token": ...}` (never in the URL, F14).
- **Auth:** access token in memory, refresh token in `localStorage` `cadstudio.refresh`. Theme: `cadstudio.theme.<userId>` and device default `cadstudio.theme`; `html[data-theme]` is resolved light or dark.
- **Screenshot workflow:** baselines are committed; `npm run e2e` compares (1% pixel tolerance, reduced motion on). After an intentional visual change run `npm run e2e:update`, open the changed PNGs, and commit them. Baselines are Chromium on Linux; regenerate on Windows or macOS first run. Install the browser once with `npx playwright install chromium`.
- **Gotchas:** TypeScript is pinned to 5.9 (`openapi-typescript` breaks on 7). After any API change run `python scripts/export_openapi.py` then `npm run gen:api`. Playwright runs `npm run build` and serves `dist/` on port 4173 (reuses a running server). Tooltip clones its child to set `aria-describedby`, so wrap exactly one focusable element. `ResizeHandle` lives inside the panel `aside` (axe landmark rule).
- **Numbers:** Vitest 24 (14 primitives, 10 stores), Playwright 15 (10 behaviour and axe, 5 screenshot tests, 6 baselines), bundle 280 kB JS (89 kB gzip).
