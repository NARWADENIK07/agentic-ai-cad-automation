# F19 — Local CAD bridge

| | |
|---|---|
| Phase | 4 Interface |
| Depends on | F14, F13 |
| Spec depth | detailed |
| Branch | `feature/F19-local-bridge` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F19`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Let the hosted backend (and so the web UI) drive CAD on the user's own workstation through an authenticated, scoped bridge that **the workstation connects outward**. No unauthenticated port, no inbound LAN exposure. To the agent the bridge is just another adapter (C7): `adapter_id = "bridge"`; plans, approval, validation and revisions are unchanged.

## 2. Read first

- `docs/plan/CONTRACTS.md` C1, C2, C7, C8, C10, C11
- `docs/plan/CODEMAP.md` (jobs, auth, adapters, execution/artifacts rows)
- `docs/plan/DECISIONS.md` D-018 (adapter layer), D-024 (jobs), D-025 (auth: tokens, rate limiter, local mode, WebSocket auth)
- Code: `backend/app/api/v1/ws.py`, `backend/app/api/deps.py`, `backend/app/auth/{tokens,service,limiter}.py`, `backend/app/core/runtime.py`, `backend/app/services/agent_graph.py` (`build_request_graph`), `agent_core/execution/artifacts.py` (how files are read back), `cad_adapters/base/{adapter,models}.py`, `cad_adapters/mock/adapter.py`

## 3. Build

### 3.1 Design in brief (ADR D-030)

```
 browser/web ──HTTPS──► backend ◄──outbound WSS── cad_bridge (user's PC) ──► FreeCADAdapter / MockAdapter
                         │  agent graph → RemoteBridgeAdapter (C7) → BridgeHub → one live socket per device
```

- The backend never connects to the PC. The PC dials `/api/v1/bridge/connect`. The bridge process opens **no listener by default**.
- `RemoteBridgeAdapter` implements `CADAdapter`; the sync job worker calls it, it forwards one command over the socket (thread-safe hand-off to the event loop) and waits with a timeout. Agent code is unchanged.
- **Files.** The agent reads native/STEP/GLB files from local paths (`artifacts.py` `_file_of`). So `export_document` on the remote adapter asks the bridge to send the file (chunked, sha256 and size verified), writes it to `<workspace>/bridge_cache/<session_id>/`, and returns that path in `data["file"]`. Documents the operations create stay in the bridge's own workspace; only exports cross the wire. Uploading an existing revision to the bridge (needed to *modify* a document) is out of scope (F10 cannot execute modify intents yet, F21).

### 3.2 Pairing and credentials (token lifetimes)

| Credential | Made by | Lifetime | Stored | Notes |
|---|---|---|---|---|
| Pairing code | `POST /bridge/pairings` (any signed-in user) | 10 min, **single use** | SHA-256 only | 8 chars, no 0/O/1/I/L; shown once; max 5 open codes per user |
| Device secret | `POST /bridge/pair` (public, rate limited, code + machine name) | 30 days, revocable, **reusable for every reconnect** until it expires or is revoked (only pairing codes are single-use) | SHA-256 only | 32 random bytes; bound to the user who made the code; shown once; the bridge keeps it owner-only (`0600`; Windows: user profile) |
| Bridge session | WebSocket handshake with the device secret | until disconnect or revoke; max 12 h, then reconnect | row `bridge_sessions` | one live session per device (a new one replaces the old); returns a random per-session **grant key** |
| Command grant | the hub, for every command | 120 s | not stored | HMAC-SHA256 with the session key over `{session_id, user_id, project_id, document, command, nonce, exp}`; bridge verifies, checks scope and expiry, rejects a repeated nonce |

Binding: device -> user; session -> device; grant -> session + project + document + command. A job of user B can never obtain a grant on user A's device (hub checks `device.user_id == actor`, else `PERMISSION_DENIED`/`NOT_FOUND`). Project membership and role are still enforced by the existing `scope_for` gate (`request.create`), so the bridge adds no weaker path.

Revocation: `DELETE /bridge/devices/{id}` marks the device revoked, deletes nothing else, closes the live socket (code 4401) and fails in-flight commands with `SESSION_UNAVAILABLE`. The hub also re-reads the device row on every heartbeat (every 10 s), so revocation works across processes. Changing or logging out the user does not revoke devices; the device list shows them and the user revokes explicitly.

### 3.3 Bridge protocol (add as contract C16, version 1.6)

JSON text frames, UTF-8, max 1 MiB per frame, every frame `{"v": 1, "type": "<name>", ...}`. Both sides validate with Pydantic models in one shared module `common/bridge_protocol.py` (imports no web framework and no CAD library; it lives in `common/` so the backend and the bridge can both use it without importing each other).

Bridge -> server (allowlist): `hello` (device secret in the **first frame**, never the URL; bridge version, protocol versions, adapter id, capability summary), `result` (`id`, a C1 envelope), `file_begin` / `file_chunk` / `file_end` (an `export_document` command streams the file before its `result`; the bridge-local path never crosses the wire) (`id`, `sha256`, `size`; chunk <= 256 KiB base64), `heartbeat`, `bye`.
Server -> bridge (allowlist): `welcome` (`session_id`, grant key, limits, server time), `command` (`id`, `grant`, `command`, `body`), `cancel` (`id`), `ping`, `revoked`.
Commands: `connect`, `health_check`, `get_capabilities`, `inspect_document`, `execute_operation`, `validate_document`, `export_document` (the C7 methods; bodies are the C7 request models). Nothing else: no shell, no path, no script, no free-form string reaches an interpreter. The bridge maps a command to the **adapter's typed method**; operation names must be in the adapter's C5 registry. Document names are bare names (`DocumentRef` pattern).
Error handling: an unknown `type`, bad JSON, schema failure, oversize frame, wrong direction, or wrong state (anything before `hello`) is rejected with `{"type":"error", code: INVALID_PARAMETERS|PERMISSION_DENIED, ...}` and written to `auth_events` as `bridge_message_rejected` (type name truncated to 40 chars, no payload). Three rejections in a session close it (1008). A command the bridge refuses (bad grant, expired, replayed nonce, out-of-scope document) returns a failed `result` and logs locally.
Versioning: the bridge sends `protocol_versions`; the server picks one or closes with `CAD_VERSION_UNSUPPORTED`.

### 3.4 Transport security

- The bridge refuses a non-TLS URL (`ws://`) unless its host is loopback (dev). `wss://` verifies certificates with the system store; no "insecure" flag.
- Tokens go in frames, not URLs (consistent with D-025). Logs redact secrets, grants, codes (existing `redact` by key name; add `grant`, `device_secret`, `pairing_code` keys, with a test).
- **Unauthenticated sockets:** the first frame must be a valid `hello` within **5 s** of accept, else close 1008 (`AUTHENTICATION_REQUIRED`). Before `hello` succeeds, frames are capped at 4 KiB, only one frame is read, and no more than 20 unauthenticated sockets are open at once (per client address 3); a failed `hello` is audited and rate limited. No other server work happens for such a socket.
- Server limits: 1 MiB frame, 4 pending commands per device, 50 MiB per transferred file (`MAX_UPLOAD_BYTES`), heartbeat timeout 30 s, pairing and connect attempts through the existing `RateLimiter`.

### 3.5 Backend pieces (new, additive)

- `backend/app/bridge/`: `store.py` (devices, pairings, sessions via SQLAlchemy), `hub.py` (`BridgeHub`: live sockets by device id, `call(device, grant_scope, command, body, timeout)`, cancel on token, heartbeat, revoke), `remote_adapter.py` (`RemoteBridgeAdapter`), `service.py` (pairing, devices, sessions; DB only). Grant signing and the frames are in `common/bridge_protocol.py`, shared with the bridge.
- Tables via migration `0005_bridge.py`: `bridge_pairings`, `bridge_devices`, `bridge_sessions` (not project-scoped; user-scoped like `auth_sessions`). Events go to `auth_events` kinds: `bridge_pairing_created`, `bridge_paired`, `bridge_pair_failed`, `bridge_connected`, `bridge_disconnected`, `bridge_revoked`, `bridge_message_rejected`, `bridge_grant_denied`.
- Routes (`api/v1/bridge.py`), all authenticated except `pair`:
  `POST /bridge/pairings`, `POST /bridge/pair` (public, rate limited), `GET /bridge/devices` (own devices: name, platform, status `online|offline|revoked`, last seen, CAD version and adapter from `hello`), `DELETE /bridge/devices/{id}`, `GET /bridge/sessions` (own, recent), `WS /bridge/connect`.
  Local mode (`CADSTUDIO_AUTH_MODE=local`): the same routes work for `usr_local`; the connect socket still needs the device secret.
- `ApiRuntime`: field `bridge` (lazy hub); `close()` closes sockets. `build_request_graph` resolves `adapter_id == "bridge"` to `RemoteBridgeAdapter` for the caller's one online device (none online -> `SESSION_UNAVAILABLE`, retryable, message "Your CAD bridge is offline"; more than one online -> the request may name `bridge:<device_id>`). `GET /adapters` lists `bridge` with `available` when the caller has an online device. Cancel: the job's `CancelToken` sends `cancel` and fails the wait with the existing cancelled path.
- No new role action: pairing and listing are the user's own resources (any role in any organization); using the bridge in a project needs the normal `request.create` action. Admins cannot see other users' devices.

### 3.6 Bridge process (`cad_bridge/`, new top-level package)

- `client.py` (async `websockets` client, reconnect with capped jittered backoff, resume nothing: in-flight commands fail on disconnect and the job's recovery policy decides), `service.py` (verifies the grant, dispatches to the **local** adapter registry: `freecad` (default when installed) or `mock`; one command at a time per document), `credentials.py` (reads/writes the device secret file, mode `0600`), `cli.py`: `python -m cad_bridge pair --server URL --code XXXX-XXXX --name "Office PC"`, `python -m cad_bridge run`, `python -m cad_bridge status`, `python -m cad_bridge unpair`.
- Local listener: **none by default**. Optional `--status-port N` serves `GET /status` on `127.0.0.1` only, with a random bearer token printed at start; anything else is 401, `Host`/`Origin` must be loopback (DNS-rebinding guard). Refuse `--status-host` values that are not loopback. This is for F20's tray status; F20 may use it, nothing else may.
- `cad_bridge` imports adapters (allowed: the bridge is on the adapter side); `agent_core`, `llm_gateway` and `backend` must not import it, and it must not import them (isolation test, like F07).

## 4. Out of scope (do not build)

- Desktop UI shell (F20) and any web screen for pairing or devices (F20 owns the user-facing pairing flow; F19 delivers the API and CLI). Record this as an Open issue.
- Remote CAD workers in the cloud; multi-bridge scheduling; uploading existing revisions to the bridge (modify intents, F21); an installer or auto-start (F31); mutual TLS or hardware-bound keys; mobile.
- Changing the agent graph, the job queue or the revision store.

## 5. Contracts touched

Adds **C16 Bridge protocol** (frames, allowlist, grants, pairing, file transfer, error mapping) and notes under C11 (routes) and C2 (`SESSION_UNAVAILABLE` for an offline bridge; `PERMISSION_DENIED` for another user's device; `CAD_VERSION_UNSUPPORTED` for protocol mismatch). No existing shape changes. Contracts version 1.6, ADR D-030 with the security review.

## 6. Tests required

New folder `tests/bridge/` (all `unit`, no FreeCAD; a real uvicorn server on `127.0.0.1` in a thread plus the real bridge client with `MockAdapter`, no mocks of the socket):

- Pairing succeeds once; a reused code fails; an expired code (clock injected) fails; a wrong code is rate limited and audited; the code is stored hashed
- Device secret is reusable: two successive connects with the same secret both succeed; wrong secret, revoked device, expired device -> closed with `AUTHENTICATION_REQUIRED`
- A message outside the allowlist, bad JSON, oversize frame, a command-direction frame sent by the bridge, and any frame before `hello` are rejected and audited; three in a row close the session
- A revoked device is disconnected within one heartbeat and its in-flight command fails with `SESSION_UNAVAILABLE`
- **Another user's device** is denied (`NOT_FOUND`/`PERMISSION_DENIED`), another user's bridge does not appear in `GET /bridge/devices`, and a grant for project A is refused by the bridge for project B or for a document outside the grant
- Grant: expired, tampered, replayed nonce, wrong session -> bridge refuses (unit tests of `grants.py` and one live test)
- Full flow: sign in, pair, connect, send a request with `adapter_id="bridge"`, approve, completed with a revision whose file came through the bridge (sha256 equals the bridge-side file); a file whose hash or size differs is rejected (`EXPORT_FAILED`); a file over the limit is rejected
- Bridge offline -> request fails with retryable `SESSION_UNAVAILABLE`; job cancel sends `cancel` and the job ends `cancelled`
- A socket that sends no `hello` within the timeout is closed; an oversize first frame is closed; the unauthenticated socket cap refuses extra connections
- Plain `ws://` to a non-loopback host is refused by the client; secrets, grants and codes never appear in captured logs
- **Port scan test:** with the bridge running (default options) it owns no listening socket (check the process's sockets); with `--status-port` the socket is bound to `127.0.0.1` only, a connection to the host's non-loopback address is refused (skipped when the machine has no non-loopback address), and the endpoint answers 401 without the token and 403 for a foreign `Host`
- Isolation: `agent_core`, `llm_gateway`, `backend` do not import `cad_bridge`; `common/bridge_protocol.py` imports no web framework or CAD library
- One `freecad` test: the bridge with the real `FreeCADAdapter` creates a box through the backend and the STEP file arrives intact
- Existing suites keep passing; `docs/openapi.json` regenerated and current; migration test (models equal migrations)

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] Pairing, connect, revoke and the full `adapter_id="bridge"` request flow pass the tests above (`tests/bridge`: 102 passed; evidence in PROGRESS)
- [x] Security review notes (threat list: stolen device secret, stolen pairing code, replayed grant, malicious server frame, malicious file frame, DNS rebinding on the status port, log leakage, revoked-but-connected) added to DECISIONS.md as D-030, each with the control and the test that proves it
- [x] Bridge protocol documented in CONTRACTS as C16 (version 1.6) and listed in the PROGRESS contract log
- [x] `docs/openapi.json` current; CODEMAP rows for `cad_bridge/`, `backend/app/bridge/`, new routes and tests; open issues recorded (web pairing UI -> F20, upload-to-bridge -> F21, tamper-evident audit -> F30, per-process rate limiter)
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Pairing flow and token lifetimes
- Message schema

- **Pairing flow.** Signed-in user `POST /api/v1/bridge/pairings` -> `{code: "ABCD-EFGH", expires_at}` (10 min, single use, max 5 open). On the workstation `python -m cad_bridge pair --server https://HOST --code ABCD-EFGH --name "Office PC"` calls `POST /bridge/pair` and saves `{server, device_id, device_secret, expires_at}` to `$CADBRIDGE_HOME` or `~/.cadstudio-bridge/bridge.json` (0600). `python -m cad_bridge run --adapter freecad|mock` connects.
- **Lifetimes.** Pairing code 10 min single use; device secret 30 days, reusable for all reconnects, revocable (`DELETE /bridge/devices/{id}`); session grant key = one connection; command grant 120 s with a single-use nonce. Heartbeat 10 s; silent for 3 intervals is dropped; hello within 5 s.
- **Message schema.** C16 in CONTRACTS; code in `common/bridge_protocol.py`. Commands: `connect health_check get_capabilities inspect_document execute_operation validate_document export_document`.
- **Use from the agent.** Request body `adapter_id: "bridge"` (or `"bridge:<device id>"` when more than one of the caller's bridges is online). No bridge online: the job fails with retryable `SESSION_UNAVAILABLE`. Revisions are saved on the server from files the bridge streamed; documents (`<tag>_sN`) stay on the workstation under `<bridge workspace>/<project id>/`.
- **Gotchas.** (1) Test harness: use `tests/bridge/bridge_support.py` (`Live`, `RunningBridge`); REST calls must go to the real server, not `TestClient`, because the hub's sockets belong to uvicorn's loop. (2) Test file basenames must be unique across `tests/` (a `test_flow.py` clash broke collection). (3) Auth event kinds are limited to 32 characters. (4) `GET /adapters` now returns a `bridge` item, so the Settings "CAD systems" tab shows it. (5) Run uvicorn with `--ws-max-size 1048576`. (6) `ApiRuntime.close()` closes the hub; `bridge_options` (`hello_timeout`, `heartbeat_seconds`, `max_*`, `clock`) are for tests.
- **Counts.** 102 new tests in `tests/bridge`. Whole suite: 744 passed + 1 skipped without FreeCAD, 75 passed + 1 skipped with FreeCAD.
