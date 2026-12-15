# Threat model (F30)

Status: **started 2026-12-16, review in progress.** Written from the code as read in this session. A row says `reviewed` only when a person or I read the code named in it; `not yet reviewed` means exactly that. Nothing here is a pass until `RELEASE_GATE.md` cites a test run.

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
| P8 | `cad_bridge/` (bridge executor) | not yet reviewed beyond `tests/bridge/test_network.py:283`, which scans for `exec(`, `eval(`, `os.system`, `shell=True`, `__import__(` | | | | | | **not yet reviewed** |

## Review table: path reads and writes

Guards found so far: `storage/revisions/paths.py::ensure_inside` (resolves links, requires the root); `cad_engine/executor/primitives.py` lines 307, 404, 519, 556 (`resolve()` then `is_relative_to(workspace_root)`); `backend/app/services/conversion.py:197-200` (relative check plus sha256); `backend/app/repositories/revision_store.py` and `storage/revisions/store.py` (root resolved once).

| ID | Site | Origin of the path or name | Guard | Verdict |
|---|---|---|---|---|
| H1 | `primitives.py` export, preview, document paths | operation parameter `name` and `target_name` | `resolve()` plus `is_relative_to` | reviewed (names are also schema-restricted; fuzz test planned) |
| H2 | `storage/revisions` | revision ids and document names | `ensure_inside` | reviewed by name only; fuzz test planned |
| H3 | `conversion.py` downloads | metadata file name from a stored record | relative check plus sha256 | reviewed |
| H4 | `cad_engine/document_manager/manager.py:92,180,351` (legacy) | `document_path` from a request | `expanduser().resolve()` and **no root check** | **F30-04**: local mode only, but a loopback caller can name any readable `.FCStd` path; decide: confine to the output folder or register |
| H5 | `backend/app/api/v1/documents.py`, `drawings.py`, `knowledge.py`, `workflows.py` upload names | request path and headers | **not yet reviewed** | pending |
| H6 | `bridge_cache/<session>/` writes in `backend/app/bridge/` | session id from the server | **not yet reviewed** (D-030 says the hub writes and a remote `file` key is dropped) | pending |
| H7 | `automation_engine` macro export and batch table files | workflow and batch names | **not yet reviewed** | pending |
| H8 | `engineering`, drawing intake files `<workspace>/drawings/<project_id>/` | project id from the route | **not yet reviewed** | pending |

## Findings so far (not fixed yet)

| ID | Severity | Finding | Planned fix |
|---|---|---|---|
| F30-01 | medium | `primitives.py:600` gives FreeCAD the whole server environment, including the signing secret, database URL and any provider key. FreeCAD runs only our runtime script, so exploitation needs a FreeCAD or runtime bug, but a CAD process has no need for those values | build the environment from an allowlist (`PATH`, `HOME`, `LANG`, `SYSTEMROOT`, `TEMP`, `FREECAD*`, `SNAP*`, display and Qt variables that FreeCAD needs) plus the request variable; prove FreeCAD still runs (`-m freecad`) and that a secret set in the server environment is absent in the child |
| F30-02 | low | `communicate()` buffers all output in memory until the process ends or times out; a runaway child can fill memory before the timeout | read with a byte cap and kill past it; or redirect to a capped file |
| F30-03 | low | legacy `run_macro` inherits the environment and keeps unbounded output in its report | same allowlist and a cap, or register as legacy-only |
| F30-04 | low (local mode only) | legacy document manager accepts any path | confine or register |

## Not covered (see the register when it exists)

External penetration test; Windows; PostgreSQL beyond migrations; multi-process rate limits.
