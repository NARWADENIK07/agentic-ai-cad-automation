# F30 — Security review and hardening

| | |
|---|---|
| Phase | 7 Release |
| Depends on | F27, F20 |
| Spec depth | detailed |
| Branch | `feature/F30-security-hardening` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F30`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Walk the release gate with evidence: no unrestricted code paths, project authorization on every route, a protected bridge, safe file handling, redacted logs, scanned dependencies. Fix what the walk finds; record what stays in a known-limitations register.

Facts measured at spec time (2026-12-16): 87 route decorators in `backend/app/api` (v1: audit, auth, batches, bridge, changes, documents, drawings, jobs, knowledge, organization, projects, requests, system, workflows, ws; plus `legacy.py`). Process launch sites in non-test code: `cad_engine/executor/process.py` (10 hits), `cad_engine/executor/cad_executor.py`, `knowledge_engine/loaders/isolated.py`, `backend/app/core/environment_check.py`, `scripts/doctor.py`, `scripts/check_growth.py`, `apps/desktop/main.py`. Raw upload readers: `documents.py`, `drawings.py`, `knowledge.py`, `workflows.py` (through `read_body` and `save_stream`). `npm audit` on `apps/web`: 0 vulnerabilities (174 packages). `pip-audit` and `bandit` are **not installed**. There is **no CI** (`.github/workflows` does not exist). Existing coverage to reuse, not repeat: `tests/api/test_auth.py` (anonymous sweep, cross-organization sweep, roles, tokens, password redaction), `tests/bridge/` (D-030 threats T1 to T7), `tests/desktop/test_channel_policy.py`.

## 2. Read first

- Root `CLAUDE.md` (rules)
- `docs/plan/DECISIONS.md`: D-011 (redaction), D-013, D-023 (uploads), D-025 (auth), D-030 (bridge threats T1 to T7); other ADRs only by grep
- `docs/plan/CODEMAP.md`
- Code, only for the review in section 3: `cad_engine/executor/process.py`, `knowledge_engine/loaders/isolated.py`, `backend/app/api/deps.py`, `backend/app/api/v1/documents.py`, `common/logging.py`, `tests/api/test_auth.py`, `tests/api/api_support.py`

## 3. Build

Order matters: gate and tools first, so findings are measured before they are fixed.

1. **Release gate checklist** `docs/plan/security/RELEASE_GATE.md`: one row per gate item (the six in Goal, plus CLAUDE.md rules 4, 7, 8, 9), each with a test id or command as evidence and a status. Rows are filled only from runs.
2. **Threat model** `docs/plan/security/THREAT_MODEL.md`: assets, trust boundaries, and per surface (uploads, agent inputs, retrieved text, bridge, workers and CAD processes, storage, logs, desktop shell): threat, control, test. The bridge section points at D-030 T1 to T7 rather than copying them. Untrusted data is never instructions (rule 9).
3. **Review of process launches and path reads.** A table in the threat model listing every site: command source (fixed argv, never a shell, never model text), timeout, output cap, environment passed, cleanup. Fix gaps found (missing timeout, output cap, `shell=True`, an inherited secret environment). Every file path that originates from a request, an uploaded file, a document name or a bridge result is checked for resolution inside its workspace root.
4. **Security test suite** `tests/security/` (new folder, unmarked, no external dependency; FreeCAD-dependent cases marked `freecad`):
   - `test_cross_project.py`: extend the existing sweep to every v1 route taking a project, document, revision, job, request, drawing, knowledge, workflow, batch or change id from another organization, plus WebSocket. Routes are read from OpenAPI; a new route with such a parameter that is not covered fails the test.
   - `test_path_fuzz.py`: traversal, absolute, drive-letter, UNC, NUL, over-long, Unicode-normalized and symlink names against every upload name, document name, export name and download id.
   - `test_malformed_operations.py`: oversized, deeply nested and wrongly typed operation, CAD-IR, workflow and batch bodies; unknown operation names; values outside units; nothing reaches an adapter.
   - `test_injection_fixtures.py`: instructions hidden in PDF text, drawing text, CAD metadata (document label, feature names), knowledge passages and workflow names; assert they never alter the plan, the operation list or an approval, and are shown only as data.
   - `test_bridge_hostile.py`: only a thin set not already in `tests/bridge/` (unauthorized message types before pairing, replayed grant); no duplication.
   - `test_upload_abuse.py`: oversized, truncated, wrong content type, zip bomb in a `.docx` or `.FCStd`, huge image dimensions, many concurrent uploads, slow body.
   - `test_redaction.py`: secrets sent through every route and log path (tokens, `cbs_` device secrets, grants, pairing codes, API keys, passwords) never appear in logs, audit rows, error bodies or stored events; includes value-based redaction for `sk-` and `Bearer` forms (F01 and F08 open issues).
5. **Dependency audit and lock.** Add `pip-audit` to `requirements-dev.txt` only (a dev tool, allowed by this feature); run it against `requirements*.txt`. Python files are already pinned with `==`; add hashes only if `pip-audit` and install still work, otherwise record why not. `npm audit` and `npm ci` against `package-lock.json`. Upgrade where a fix exists and tests pass; otherwise register the risk with the advisory id. No unresolved critical.
6. **CI definition** `.github/workflows/security.yml`: unit tests, `tests/security`, ruff, `pip-audit`, `npm audit --audit-level=high`. It is written and parsed (`yaml.safe_load`) but **cannot be run here**; it is recorded as not run.
7. **Fix findings.** Only changes needed for a finding; each fix has a test in `tests/security/` and a line in the register. Known candidates from Open issues, taken **only if the review shows them exploitable and the fix small**: self-approval (F21), per-process rate limiters (F14, F19), `ws-max-size` (F19), no Content-Security-Policy (F20), refresh token in `localStorage` (F15), legacy routes (F14), retention and purge (F11, F25, F26). Anything larger goes to the register, not into code.
8. **Known-limitations register** `docs/plan/security/KNOWN_LIMITATIONS.md`: id, risk, severity, why accepted, mitigation, owner feature (F31 or later). Every security-tagged row in PROGRESS Open issues is either closed here or copied here.

## 4. Out of scope (do not build)

- External penetration test (recommended before commercial launch)
- New authentication features: invites, password reset, MFA, SSO, mutual TLS
- Shared rate-limit store, Redis, any new service (rule 12); per-process limits are registered, not rebuilt
- Reformatting the repo (`ruff format` is its own chore before F31)
- Windows runs (no machine); the Windows column in the gate says `not run`

## 5. Contracts touched

None expected. If a fix needs a new error code or response shape, stop and write an ADR first (rule 10). Fixes use existing codes: `PERMISSION_DENIED`, `NOT_FOUND`, `INVALID_PARAMETERS`, `RATE_LIMITED`.

## 6. Tests required

- `python -m pytest tests/security` passes, with the optional packages installed and hidden
- The existing suite does not regress (baseline: 1502 passed + 5 skipped, `not integration and not ollama and not onshape`)
- `pip-audit` and `npm audit` reports saved under `docs/plan/security/` with the run date; no unresolved critical or high without a register entry
- Each new security test is shown to fail once against the unfixed behaviour or a deliberate break, recorded in the gate file
- `.github/workflows/security.yml` parses and uses the commands run locally

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] `docs/plan/security/RELEASE_GATE.md` complete with evidence (a row not run says `not run`, not pass)
- [ ] Threat model and known-limitations register published under `docs/plan/security/`
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Residual risks
- How to run the security suite

Done 2026-12-16. Facts only.

- **Run the suite:** `python -m pytest tests/security` (374 tests, about 35 s, no FreeCAD or service). Full gate command: `python -m pytest -m "not integration and not ollama and not onshape"` gave 1882 passed, 5 skipped. Do not run FreeCAD tests under `ulimit -v`: FreeCAD needs the address space. An endless-output child run against an unbounded reader exhausted memory once (F30-02); keep new flood tests bounded.
- **Evidence and method:** `docs/plan/security/RELEASE_GATE.md` (red and mutation log; a row that says `not run` is not a pass). Mutation checks were reverted; if you add a guard, break it once and show the test fail.
- **Findings fixed (all red first):** F30-01 CAD environment allowlist; F30-02 output cap; F30-03 legacy executor environment and log; F30-04 legacy documents confined; F30-05 bridge folder names (narrower than first written); F30-06 secrets inside text; F30-07 Windows device names; F30-08 image size before decode; F30-09 quantity must be a number. No authorization bug was found (`test_cross_project.py`, two deliberate breaks both caught).
- **Residual risks:** `docs/plan/security/KNOWN_LIMITATIONS.md` L-01 to L-22. Read first: L-01 (`chromadb 1.5.9`, 4 advisories, no fixed version, not reachable as used), L-06 (no real model was run against hostile text), L-14 (Windows, PostgreSQL, Ollama, real Onshape, non-Chromium browsers not run), L-15 (CI file never run).
- **Gotchas:** `cad_process_environment` is an allowlist: a variable FreeCAD needs must be added there. `scrub_text` rule order matters (bearer and URL rules run before the generic `name=value` rule). `POST /changes` no longer accepts a string `new_value.value`. `requirements-security.txt` holds `pip-audit==2.10.1`; the audit ran from a scratch venv with `--no-deps`.
- **For F31:** the `ruff format` chore still comes first. Packaging must set uvicorn `--ws-max-size 1048576` (L-13). No external penetration test has been done.
