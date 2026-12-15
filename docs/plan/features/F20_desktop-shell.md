# F20 — Desktop shell (Milestone M4)

| | |
|---|---|
| Phase | 4 Interface |
| Depends on | F19, F18 |
| Spec depth | detailed |
| Branch | `feature/F20-desktop-shell` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F20`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M4 Hybrid.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

A PySide6 desktop application that hosts the same Claude-style web UI (the built `apps/web/dist`) in QtWebEngine and adds a few native capabilities: CAD/bridge status in a tray icon and a status strip, native open-file dialog, reveal in folder. No second UI is written. Reaches Milestone M4.

## 2. Read first

- `docs/plan/DECISIONS.md` D-006 (and D-008 for the brand rules)
- `docs/plan/DESIGN_SYSTEM.md` (section on fonts and offline)
- `docs/plan/CODEMAP.md` (web app, bridge, status port)
- `cad_bridge/status.py` and `cad_bridge/cli.py` (the loopback status port the shell reads)

## 3. Spike result (done at spec time, 2026-12-15)

PySide6 6.12.1 installs into the app venv (`pip install PySide6==6.12.1`, includes QtWebEngine) and `QWebEngineView` loads a page headless (`QT_QPA_PLATFORM=offscreen`, `--no-sandbox` flag needed only for CI). D-006 is confirmed in principle; it becomes Accepted when the build passes the tests below. Fallback if QtWebEngine fails on a target OS: pure PySide6 widgets from the same tokens (not built now).

## 4. Design decisions

1. **Origin.** The web app uses relative `/api/v1` and `location.host` for WebSockets, and the API has no CORS. The shell therefore runs a small **loopback gateway** (ASGI app on `127.0.0.1`, started by uvicorn in a thread): it serves `apps/web/dist` (SPA fallback to `index.html`) and forwards `/api/**` to the configured server, HTTP through `httpx` and WebSocket through `websockets` (both already installed). The web app is unchanged. Server URL: setting `server_url` (default `http://127.0.0.1:8000`); the same account and project state as the browser because it is the same API.
2. **Stable origin.** `localStorage` (refresh token) is per origin, so the gateway uses a fixed preferred port (default `47800`, setting `gateway_port`), and falls back to a random free one with a visible notice. The fallback applies to any preferred port, the default and a user-configured `gateway_port` alike; it never aborts the start. The notice states the port that was busy, the port in use, and that **a different port is a different origin, so the user must sign in again for this session** (the saved sign-in returns when the preferred port is free). The notice text is a constant (`PORT_FALLBACK_NOTICE`) in `gateway.py`. The profile is persistent (`QWebEngineProfile` with a storage path under the user data dir).
3. **Navigation lock.** The view may load only the gateway origin. Any other navigation, new window or `http(s)` link opens in the system browser (`QDesktopServices`) and is denied inside the view. Remote URLs are never loaded, JavaScript dialogs for other origins are ignored, no `file:` access, no web-security relaxations, dev tools off unless `--devtools`.
4. **Channel allowlist (new contract C17).** One `QWebChannel` object `desktop` exposed **only** to the gateway origin, with three slots and nothing else:
   - `openFileDialog(kind: "fcstd"|"step"|"any") -> {name, size, data_base64} | null` (the user picks the file; the shell reads it and returns name, size and base64 content; refuses above the API upload limit, which the build step reads from the API code. The page never receives the path. The web app then uploads through the normal import route.)
   - `revealInFolder(artifact_path: str) -> bool` (only paths inside the shell's download folder or the configured workspace; resolved and checked with `ensure_inside`; no arbitrary path).
   - `bridgeStatus() -> {state: "offline"|"connecting"|"online"|"unknown", adapter_id, cad_version, device, checked_at}` (reads the bridge status port; also pushed as a signal every 3 s).
   Every other name, and any call from another origin, is rejected with an error object using C2 (`PERMISSION_DENIED`). A pure-Python `ChannelPolicy` class holds the allowlist and is what the tests drive, so they need no GUI. Arguments are validated with Pydantic; sizes and strings are bounded.
5. **Bridge status.** The shell never starts CAD or the bridge. It reads the F19 status port (`bridge_status_url`, `bridge_status_token` from the settings file; token stored with 0600 permissions, never logged). A tray icon (`QSystemTrayIcon`) shows the state (grey offline, amber connecting, green online) with a menu: Show window, Bridge status, Quit. A thin native status strip under the web view shows: "CAD: FreeCAD 1.1.4 via bridge Office PC" / "No CAD connected", and **"Model: local (Ollama)"** vs "cloud" from `GET /api/v1/diagnostics` so the local-model option is stated plainly.
6. **Offline start.** Fonts are already self-hosted in `dist` (61 woff files). With the server unreachable, the shell still opens and shows a native "Cannot reach the server at URL" panel with Retry and Change server; it does not show a blank page. A test blocks all network except loopback and starts the shell.
7. **Menu.** File (Open CAD file…, Quit), View (Reload, Zoom in/out/reset, Toggle theme is left to the web app), Help (About, Open logs folder). Open CAD file calls the same upload path the web import dialog uses by sending a DOM event `desktop:file-chosen` the web app listens for (small additive change in `apps/web`, covered by a Vitest test).
8. **Code layout** (`apps/desktop/`; `apps/__init__.py` not needed): `main.py` (entry), `settings.py` (`DesktopSettings`, JSON in the user config dir, env `CADSTUDIO_DESKTOP_HOME`), `gateway.py` (ASGI app + `GatewayServer`), `channel.py` (`ChannelPolicy`, `DesktopChannel` QObject), `bridge_status.py` (poller), `window.py` (`MainWindow`, status strip, error panel), `tray.py`, `navigation.py` (`NavigationGuard` pure). Pure modules import no Qt so they test without a display.
9. **Dependencies.** Add `PySide6==6.12.1` to `requirements.txt` (already named in F00 as resolving). No other new package.

## 5. Build order

1. `settings.py`, `navigation.py`, `channel.py::ChannelPolicy` (pure) with unit tests.
2. `gateway.py`: static serving, SPA fallback, HTTP and WebSocket forwarding, header allowlist, size limits; tests against a real loopback API (reuse `tests/e2e/web_backend.py` harness or a tiny ASGI stub).
3. `bridge_status.py` poller against `cad_bridge.status.StatusServer`.
4. Qt layer: `window.py`, `tray.py`, `DesktopChannel`, menu; offscreen smoke test.
5. Web additive change: listener for `desktop:file-chosen` in the import dialog; Vitest test.
6. Docs: D-006 Accepted (ADR addendum D-031), C17 in CONTRACTS (version 1.7), CODEMAP, README section, PROGRESS.

## 6. Tests required

Markers: `freecad` for FreeCAD, none for the rest. GUI tests set `QT_QPA_PLATFORM=offscreen` and skip with a clear reason if QtWebEngine cannot start.

- `tests/desktop/test_channel_policy.py`: allowlist exact; unlisted name rejected; wrong origin rejected; oversized and malformed arguments rejected; `revealInFolder` refuses `../` and absolute paths outside the allowed roots; paths never returned to the page.
- `tests/desktop/test_navigation.py`: only the gateway origin loads; others go to the system browser; `file:`, `javascript:`, `data:` refused.
- `tests/desktop/test_gateway.py`: serves `index.html` and an asset; SPA fallback; `/api` HTTP and WebSocket forwarded with correct status and body; hop-by-hop headers stripped; upstream down gives a 502 envelope (C11); no path traversal out of `dist`; secrets not logged.
- `tests/desktop/test_gateway_port.py`: with the default port 47800 held by another socket, the gateway starts on another port; the same with a user-configured `gateway_port` held; the result carries `fell_back=True`, the busy and actual ports; the notice text contains the busy port, the used port and the words "sign in again"; with the preferred port free there is no fallback and no notice.
- `tests/desktop/test_bridge_status.py`: maps the status port to the four states; wrong token means `unknown`; unreachable means `offline`.
- `tests/desktop/test_shell_smoke.py` (offscreen): window opens, the web UI loads from the gateway (title "CAD Studio"), the bridge status strip shows a state, an unlisted channel call is rejected from inside the page, offline server shows the error panel.
- `tests/desktop/test_flagship_desktop.py` (marker `freecad`): the flagship plate flow runs in the shell against the real API with FreeCAD (driven through the page with `runJavaScript`), ending with a validated revision.
- Screenshot parity: grab the web view in the shell and the same page in Playwright Chromium at 1280x800; compare with a tolerance of 3 % of pixels (fonts and WebGL are software-rendered) for sign-in, dashboard and chat.
- Vitest: `desktop:file-chosen` opens the import flow with the file.
- Existing suites keep passing: Python 744 + 1, FreeCAD 75 + 1, Vitest 54, Playwright 83; ruff clean.

## 7. Out of scope (do not build)

- Installer, code signing and auto-update (F31)
- Native-widget re-implementation of the UI
- Starting or managing the bridge or the API from the shell (only reads status)
- Pairing UI and device list screen (kept as F19 issue; the shell shows status only)
- Windows run (record as not covered)

## 8. Contracts touched

Adds **C17 Desktop channel allowlist** (additions only; ADR D-031; contracts version 1.7).

## 9. Definition of done

- [x] Milestone M4 recorded in PROGRESS.md
- [x] D-006 updated to Accepted (D-031 records the gateway and channel decisions)
- [x] All tests in section 6 pass with evidence; existing suites do not regress
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 10. Handoff

Facts for later features.

- **Run in dev:** `cd apps/web && npm ci && npm run build`, start the API (`uvicorn backend.app.api:app --ws-max-size 1048576`), then `python -m apps.desktop.main [--server URL] [--devtools]`. Details in `apps/desktop/README.md`. The shell serves `apps/web/dist` (git-ignored: rebuild after any web change).
- **Settings:** `~/.config/cadstudio-desktop/settings.json` (0600; env `CADSTUDIO_DESKTOP_HOME`): `server_url`, `gateway_port` (47800), `bridge_status_url`, `bridge_status_token`, `downloads_dir`, `workspace_dir`. There is no settings screen; edit the file.
- **Channel allowlist (C17):** `openFileDialog(kind)`, `revealInFolder(artifact_path)`, `bridgeStatus()`; signal `bridgeStatusChanged`. Everything else and any other origin: `PERMISSION_DENIED`. Policy is `apps/desktop/channel.py::ChannelPolicy`; a test requires the Qt object to declare exactly these methods.
- **Port 47800 busy:** the gateway takes a free port and shows `PORT_FALLBACK_NOTICE` (sign in again: new origin). Applies to configured ports too.
- **Page to shell events:** the shell sends a picked file as `window` event `desktop:file-chosen` (cancelable; `preventDefault()` = taken). Only `ImportDocument` (project page) listens.
- **Numbers:** `tests/desktop` 53 (52 + 1 `freecad`); parity 0.3 % (login) to 0.6 % (register) of pixels differ from Chromium at 1280x800, limit 3 %.
- **Gotchas:** (1) `QWebEngineView.grab()` is blank unless the view is the visible stack page; the test upstream needs `/api/v1/health` or the shell shows its error panel. (2) `runJavaScript` does not await promises; store the result on `window` and poll. (3) Hold a reference to a converted `QImage` while reading `constBits()` (segfault otherwise). (4) Offscreen runs set `QTWEBENGINE_CHROMIUM_FLAGS=--no-sandbox --disable-gpu`; WebGL is unavailable there, so the 3D viewer is not exercised in the shell tests. (5) Snap FreeCAD cannot read `/tmp`: the flagship test workspace is under `output/test_workspaces/`.
- **Bug found by the real run and fixed:** a FreeCAD report has checks with text or true/false values (`"valid"`, `true`); `formatCheckValue` threw and blanked the page. Now `CheckValue` covers them (Vitest test added).
- **Repo incident:** during F20 a burst of zero-byte git objects and files appeared (18 objects, `dist`, one spec). History up to the third F20 commit was intact; the branch was reset to it and the work recommitted. Cause unknown; run `git fsck` if odd errors return.
