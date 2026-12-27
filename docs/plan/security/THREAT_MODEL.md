# Threat model (F30)

Status: **2026-12-16, review of process launches and path sites complete; findings open and unfixed.** Written from the code as read in this session. A row says `reviewed` only when a person or I read the code named in it; `not yet reviewed` means exactly that. Nothing here is a pass until `RELEASE_GATE.md` cites a test run.

## Assets

User CAD documents and revisions; credentials (password hashes, refresh-token hashes, device secrets, the signing secret, LLM API keys); the audit trail; the host (files outside the workspace, other processes); other organizations' data.

## Trust boundaries

1. Browser or desktop shell to API (authenticated, project-scoped; D-025).
2. API to worker threads to CAD processes (FreeCAD runs in its own process; rule 8).
3. Server to local bridge (outbound WSS; D-030, threats T1 to T7 live there and are not repeated).
4. **Untrusted data, never instructions (rule 9):** uploads (documents, drawings, PDFs, DOCX, knowledge files, workflow files), CAD metadata, retrieved passages, model output.
5. App to LLM provider (local Ollama by default; a non-local provider is refused by project policy, D-019).

## Surfaces

| Surface | Threat | Control that exists | Test that exists | Gap or next check |
|---|---|---|---|---|
| Uploads (documents, drawings, knowledge, workflows) | oversize, slow body, wrong type, zip bomb, huge image | `read_body` / `save_stream` with a limit (D-023); knowledge PDF and DOCX parsed in an isolated child (see P3) | `tests/api/test_documents.py` (oversized), knowledge and drawing service tests | not yet reviewed: zip bombs, image pixel limits across all four readers, concurrency; planned `test_upload_abuse.py` |
| Agent input (user text, plan, operations) | injection of operations or code | operations are schema-validated and registry-checked (rule 4); plan hash must match approval (D-021) | `tests/agent`, `tests/unit/test_macro_export.py` (no exec/eval in exported macros) | planned `test_malformed_operations.py` |
| Retrieved text, PDFs, drawings, CAD metadata | text that tries to steer the agent | passages shown as quotes, never sent to a model as instructions (F26); drawing values need explicit confirmation (C19) | `tests/unit/test_knowledge_gold.py`, drawing gate tests | planned `test_injection_fixtures.py` across PDF, drawing and CAD metadata |
| API authorization | cross-project or cross-organization reads and writes | `ProjectRepository.scope_for` (non-member sees `NOT_FOUND`); every route authenticated (D-025) | `tests/api/test_auth.py::test_every_project_route_denies_another_organization`, `::test_no_route_is_reachable_without_authentication` | planned `test_cross_project.py`: enumerate all 87 routes from OpenAPI and require coverage |
| Legacy routes | one shared output folder, no project scope | served only in local mode to loopback peers (D-025) | `tests/test_api.py` setup, `tests/api/test_auth.py` local-mode tests | decide in F30: keep (register) or remove |
| Bridge | impersonation, replay, hostile bridge output | D-030 | `tests/bridge/` | thin extra set only |
| Assistants over MCP (F58) | a hostile or misled assistant approves, edits or applies; answers in a person's plan; puts a plan into a conversation that a person has open; sends a part to an outside CAD system | closed lists of routes and actions; an assistant's plan for a new part or a change of an existing part waits for an approval that the token cannot give; only its own requests and conversations; default CAD system or live view; the assistant is named on the card (D-080) | `tests/security/test_assistant_tokens.py` (every action, every route of the app), `tests/e2e/test_mcp_stdio.py` | a program with the person's session or password can approve; no AI assistant was tested doing so (L-25) |
| Assistant token (F58) | leaked, guessed, used after revocation, used in local mode | 256 random bits, SHA-256 stored, 90 days, revocable, one organization; failed use is limited and audited; redacted in logs; refused in local mode; sent only to loopback or `https`, without redirects | `test_assistant_tokens.py`, `tests/unit/test_mcp_server.py` | reads and proposals until revoked: L-26 |
| Text for assistants (F58) | a part name, a request or a report tells the assistant what to do | names are `[A-Za-z0-9_-]`; texts are only in data fields; `message` and the instructions are fixed texts; an assistant that follows such a text still has no tool and no token that approves | `test_mcp_server.py::test_hostile_texts_stay_in_the_data_fields` | the client's model may still follow a quoted text: the person reads the plan |
| Workers and CAD processes | runaway process, orphan, secret leakage, output flood | no shell, own process group, tree kill, timeout, sanitized and truncated output (see P1) | `tests/unit/test_executor_*`, cancel tests | findings F30-01 and F30-02 below |
| Storage and paths | traversal, symlink escape | `ensure_inside`, `is_relative_to` checks (see paths table) | `tests/unit/test_revisions_store.py`, `tests/api/test_documents.py`, `tests/api/test_workflows_api.py` | planned `test_path_fuzz.py`; sites not yet reviewed are listed below |
| Logs and audit | secrets in logs | key-name redaction at any depth (D-011); bridge grant and pairing keys; `sanitize_output` for process output | `tests/api/test_auth.py::test_passwords_and_tokens_never_reach_logs_or_storage` | redaction is by key name only (F01 issue); planned `test_redaction.py` with value patterns |
| Desktop shell | page reaching the OS | channel allowlist (C17), loopback gateway | `tests/desktop/test_channel_policy.py`, `test_gateway.py` | no Content-Security-Policy (F20 issue) |
| Dependencies | known vulnerabilities | exact pins in `requirements*.txt`; `package-lock.json` | `npm audit`: 0 vulnerabilities, 174 packages (run 2026-12-16, network available) | `pip-audit` not installed: to be added (dev only) and run |

## Review table: process launches

Searched with `grep -rnE "subprocess\.|Popen|os\.system|create_subprocess|eval\(|exec\("` over non-test Python, plus `QProcess|startfile|webbrowser|os.popen|pickle|marshal|yaml.load`. Only the sites below launch a process; the last two patterns found nothing outside tests. `importlib.import_module` is used in `agent_core/cli.py`, `cad_bridge/cli.py` and the FreeCAD runtime probe, always with a module name from a fixed table (reviewed).

| ID | Site | Command source | Shell | Timeout | Output cap | Environment passed | Cleanup | Verdict |
|---|---|---|---|---|---|---|---|---|
| P1 | `cad_engine/executor/process.py` `SubprocessLauncher.launch`, called from `primitives.py:600` | fixed argv: FreeCAD path plus our runtime script; request travels as a JSON file named in an env var | no (`shell=False`) | yes, plus cancel token | **only after the process ends**: stdout and stderr are pipes read by `communicate`, then truncated to 4000 characters | **entire server environment** (`dict(os.environ)` at `primitives.py:600`) | own session or process group, tree kill with retries | reviewed. Finding **F30-01** (secrets inherited) and **F30-02** (unbounded buffering until timeout) |
| P2 | `cad_engine/executor/cad_executor.py:76` (legacy `run_macro`) | macro path resolved from our own operations; arguments must be strings | no | yes (default 60 s) | **none**: `capture_output=True`, full stdout and stderr go into the report | **inherited** (no `env=`) | `subprocess.run` kills the child on timeout, no process-group kill | reviewed. Finding **F30-03** (legacy path, local mode only) |
| P3 | `knowledge_engine/loaders/isolated.py:35` | `sys.executable -I worker.py <kind>`; untrusted bytes only on stdin | no | 30 s | stdout checked at 8,000,000 bytes **after** it is read | minimal (`SYSTEMROOT`, `LANG`, `LC_ALL`) | `subprocess.run` kills on timeout | reviewed. Output is held in memory before the size check (low; the worker itself caps text, exit code 3) |
| P4 | `backend/app/core/environment_check.py:92` | `git --version`, path from `shutil.which` | no | 10 s | small, fixed command | inherited | n/a | reviewed, accepted |
| P5 | `scripts/doctor.py:95` | FreeCAD path from settings or `PATH`, fixed probe code | no | yes | output parsed line by line | inherited | n/a | reviewed (developer tool, not reachable from the API except through `GET /diagnostics/environment`, which runs the probe; F18 issue about cost) |
| P6 | `scripts/check_growth.py:51,78` | fixed `git` arguments | no | none | n/a | inherited | n/a | reviewed, developer hook, accepted |
| P7 | `apps/desktop/main.py` | no process launch (`app.exec()` is the Qt event loop) | n/a | n/a | n/a | n/a | n/a | reviewed, not a launch |
| P8 | `cad_bridge/executor.py` | no process of its own: it calls the F07 adapter (FreeCAD, so P1 applies, with the bridge machine's environment). `tests/bridge/test_network.py:283` scans bridge source for `exec(`, `eval(`, `os.system`, `shell=True`, `__import__(` | n/a | via P1 | via P1 | via P1 | `close()` closes adapters | reviewed. Inherits F30-01; its own gap is F30-05 (paths below) |

## Review table: path reads and writes

Guards found so far: `storage/revisions/paths.py::ensure_inside` (resolves links, requires the root); `cad_engine/executor/primitives.py` lines 307, 404, 519, 556 (`resolve()` then `is_relative_to(workspace_root)`); `backend/app/services/conversion.py:197-200` (relative check plus sha256); `backend/app/repositories/revision_store.py` and `storage/revisions/store.py` (root resolved once).

| ID | Site | Origin of the path or name | Guard | Verdict |
|---|---|---|---|---|
| H1 | `primitives.py` export, preview, document paths | operation parameter `name` and `target_name` | `resolve()` plus `is_relative_to` | reviewed (names are also schema-restricted; fuzz test planned) |
| H2 | `storage/revisions` | revision ids and document names | `ensure_inside` | reviewed by name only; fuzz test planned |
| H3 | `conversion.py` downloads | metadata file name from a stored record | relative check plus sha256 | reviewed |
| H4 | `cad_engine/document_manager/manager.py:92,180,351` (legacy) | `document_path` from a request | `expanduser().resolve()` and **no root check** | **F30-04**: local mode only, but a loopback caller can name any readable `.FCStd` path; decide: confine to the output folder or register |
| H5 | upload writers: `services/uploads.py` (FCStd), `services/drawings.py`, `services/knowledge.py`, `services/conversion.py` | the file name is never used as a path. Names are generated (`upl_<uuid>.FCStd`, `art_<uuid>`); ids from the URL pass `parse_id`; document names pass `check_name` (`[A-Za-z0-9][A-Za-z0-9_-]{0,79}`); project ids come from the membership lookup | `parse_id`, `check_name`, `ensure_inside(workspace, ...)`; size limit while streaming (`save_stream`, `read_body`); zip entries and declared unpacked size checked in `check_fcstd` | reviewed. Residual: the unpacked size is the size the zip header declares (a lying header is not caught here; FreeCAD would be the one to read it). Workflows and batches are stored in the database, not as uploaded files (no write site found) |
| H6 | `bridge_cache/<session>/<uuid>_<name>` in `backend/app/bridge/hub.py:325-328` | session id made by the server; `name` from the bridge frame | `FILE_NAME_RE` (`^[A-Za-z0-9_-]{1,80}\.[A-Za-z0-9]{1,8}$`) and a size cap before the file opens; the sha256 is verified at the end (D-030) | reviewed |
| H7 | `cad_bridge/executor.py:102` `workspace / project_id` | `project_id` from the server's signed grant (`Field(max_length=64)`, no pattern) | HMAC proves the grant came from the paired server; **no format check on `project_id`** | **F30-05** (low): a value like `..` would make the bridge adapter's workspace the parent folder. Needs a compromised or malicious server; fix is one pattern check |
| H8 | drawing and knowledge files under `<workspace>/drawings|knowledge/<project_id>/` | `project_id` taken from the authenticated scope, `drawing_id` through `parse_id` | `ensure_inside(workspace, ...)` | reviewed. Macro export and workflow files: no file write found in `automation_engine` or `backend/app` beyond the sites above (grep of `write_bytes`, `write_text`, `open(` in `backend/app`, `knowledge_engine`, `automation_engine`, `engineering`) |

## Findings so far (not fixed yet)

| ID | Severity | Finding | Planned fix |
|---|---|---|---|
| F30-01 | medium, **fixed 2026-12-16** (`cad_process_environment`, tests in `tests/security/test_process_environment.py`) | `primitives.py:600` gives FreeCAD the whole server environment, including the signing secret, database URL and any provider key. FreeCAD runs only our runtime script, so exploitation needs a FreeCAD or runtime bug, but a CAD process has no need for those values | build the environment from an allowlist (`PATH`, `HOME`, `LANG`, `SYSTEMROOT`, `TEMP`, `FREECAD*`, `SNAP*`, display and Qt variables that FreeCAD needs) plus the request variable; prove FreeCAD still runs (`-m freecad`) and that a secret set in the server environment is absent in the child |
| F30-02 | low to medium, **fixed 2026-12-16** | `communicate()` buffers all output in memory until the process ends or times out; a runaway child can fill memory before the timeout | read with a byte cap and kill past it; or redirect to a capped file |
| F30-03 | low, **fixed in part 2026-12-16** (environment and logged copy; output still unbounded in memory on the legacy path, see the register) | legacy `run_macro` inherits the environment and keeps unbounded output in its report | same allowlist and a cap, or register as legacy-only |
| F30-04 | medium (local mode only), **fixed 2026-12-16** | legacy document manager accepts any path | confine or register |
| F30-06 | medium, **fixed 2026-12-16** | log text, exception text, free-text values and CAD process output were redacted by key name only; a bearer token, key, device secret, JWT or URL password inside text was written as is | `scrub_text` (value patterns) in `common/logging.py`, applied in `redact`, the JSON formatter and `sanitize_output`; tests in `tests/security/test_redaction.py` |
| F30-07 | low on Linux, medium on Windows, **fixed 2026-12-16** | `check_name` accepted Windows reserved device names (`con`, `nul`, `aux`, `prn`, `com1-9`, `lpt1-9`) | `RESERVED_NAMES` in `storage/revisions/paths.py`. Residual: the bridge protocol's `NAME_RE` and `primitives._DOCUMENT_NAME_RE` do not apply the list (names reach them through `check_name` or the plan; not proven for every path) |
| F30-08 | medium, **fixed 2026-12-16** | drawing images were fully decoded before the 40 MP check | `declared_pixels` reads the PNG or JPEG header first; the post-decode check stays |
| F30-09 | low, **fixed 2026-12-16** | `Quantity.value` coerced `true` to 1 and `"10"` to 10 | before-validator in `common/units.py`. Callers checked 2026-12-16: all 10 non-test construction sites go through `parse_quantity` from external data; Python producers emit floats; the workflow builder already rejected bool and non-numbers (`automation_engine/workflows/build.py:33`); the web edit path sends text such as `12 mm` as an answer, parsed by the requirements parser, not by `Quantity`. Behavior change: `POST /changes` with `new_value.value` as a string was accepted before and is now `INVALID_PARAMETERS` (no first-party client sends one; the route schema types it loosely as `dict[str, float \| str]`) |
| F30-05 | low, **fixed 2026-12-16** | bridge executor built `workspace / project_id` from a grant field. **Correction:** path characters were already refused by `SCOPE_ID_RE` in `verify_grant`, so the traversal I first wrote down did not exist; what remained was names without the `proj_` prefix and Windows device names | `PROJECT_FOLDER_RE` and `RESERVED_NAMES` (now in `common/names.py`) in `cad_bridge/executor.py` |

## Not covered (see the register when it exists)

External penetration test; Windows; PostgreSQL beyond migrations; multi-process rate limits.
