# Release gate (F30)

Rule: a row says `pass` only with a run (command, date, result) in the Evidence column. `not run` is not pass. Updated as work proceeds; the last update is in git history.

## Failing-first log

Each new security test is run once against the unfixed behaviour and the output kept here, then the fix is made.

| Test | Finding | Red run (before fix) | Green run (after fix) |
|---|---|---|---|
| `tests/security/test_process_environment.py::test_server_secrets_do_not_reach_the_cad_process` | F30-01 | 2026-12-16, `python -m pytest tests/security`: **1 failed, 1 passed**. `AssertionError: secrets inherited by the CAD process: ['ANTHROPIC_API_KEY', 'AWS_SECRET_ACCESS_KEY', 'CADSTUDIO_AUTH_SECRET', 'CADSTUDIO_DATABASE_URL', 'GITHUB_TOKEN', 'ONSHAPE_ACCESS_KEY', 'ONSHAPE_SECRET_KEY', 'OPENAI_API_KEY']` (the test was written and run before any change to `primitives.py`) | 2026-12-16 after `cad_process_environment` (allowlist in `cad_engine/executor/process.py`, used at `primitives.py`): `python -m pytest tests/security`: 3 passed; `python -m pytest -m freecad`: **143 passed, 1 skipped** on FreeCAD 1.1.4 (Snap, Linux), so FreeCAD still runs with the minimal environment; `tests/unit/test_executor_protocol.py` 41 passed |
| `tests/security/test_cross_project.py` (9 tests) | no finding: authorization held | **Mutation, not a bug:** (1) `ProjectRepository.scope_for` made to skip all checks: 3 failed, 6 passed (`alices_project` GET sweep, the actions test, the oracle test). (2) `ScopedRepository._select` made to drop the `project_id` filter: 3 failed, 6 passed (`bobs_project` sweep: alice's real ids through bob's own project, actions, oracle). Both mutations reverted with `git checkout` (working tree clean afterward) | unmutated: 9 passed (2026-12-16) |
| `tests/security/test_redaction.py` (38 cases: 9 secret shapes through log message, exception text, free-text field and process output, plus two controls) | F30-06 (new, medium): redaction is by key name only, so a secret inside a message, exception or free-text value is written as is | 2026-12-16, before any change to `common/logging.py` or `process.py`: `python -m pytest tests/security/test_redaction.py`: **36 failed, 2 passed** (the 2 are the controls: ordinary text unchanged, key-based redaction) | 2026-12-16 after `scrub_text` in `common/logging.py` (used by `redact`, the JSON formatter's message and exception, and `sanitize_output`): `tests/security`: 50 passed (3 + 9 + 38), `tests/unit/test_common_logging.py` and `test_executor_protocol.py` pass; full run `-m "not integration and not ollama and not onshape and not freecad"`: **1414 passed, 4 skipped** (was 1367 + 4 before the security tests: +47, nothing lost) |
| `tests/security/test_path_fuzz.py` (164 cases: about 45 hostile names, 11 hostile ids, link escape) | F30-07 (new, low on Linux, medium on the Windows dev machine): `check_name` accepts reserved device names (`con`, `nul`, `aux`, `prn`, `com1`..`lpt9`), which Windows cannot use as folder names and which can name a device | 2026-12-16, before any change to `storage/revisions/paths.py`: **16 failed, 148 passed** (8 reserved names x `check_name` and the import route; the import returned 201 for `aux`). Traversal, absolute, UNC, NUL, Unicode look-alike, over-long and link cases all passed | pending |

## Gate items

| # | Item | Evidence | Status |
|---|---|---|---|
| 1 | No unrestricted code paths: no `exec`, `eval`, shell or arbitrary Python from model or user text (rule 4) | Process-launch review P1 to P8 in `THREAT_MODEL.md` (grep over non-test code found no shell and no `eval`/`exec` outside the Qt loop); existing `tests/unit/test_macro_export.py`, `tests/bridge/test_network.py:283` | partial: review done, no new test yet |
| 2 | CAD processes get a minimal environment, bounded output | F30-01 fixed and proven (red then green, above). F30-02 (output cap) and F30-03 (legacy `run_macro`) open | partial |
| 3 | Project authorization on every route | existing `tests/api/test_auth.py` sweeps (made-up sub-ids) plus `tests/security/test_cross_project.py` (real ids, both through the other project and through one's own, no-oracle check, user-level routes `bridge/devices/{id}` and `organization/members/{id}`, role self-promotion). 9 passed; fails under two deliberate breaks (log above). A guard test fails if a route has a path parameter the sweep cannot fill | pass (MockAdapter; PostgreSQL and FreeCAD-backed runs not covered) |
| 4 | Bridge protected | D-030 T1 to T7 in `tests/bridge/`; F30-05 | partial: existing tests not re-run in this feature yet |
| 5 | Safe file handling (paths, uploads) | path review H1 to H8 in `THREAT_MODEL.md`; planned `test_path_fuzz.py`, `test_upload_abuse.py` | review done, tests not run |
| 6 | Redacted logs | existing `test_passwords_and_tokens_never_reach_logs_or_storage`; `tests/security/test_redaction.py` (red then green, log above). Covers 9 secret shapes in log messages, exception text, free-text fields and CAD process output. Not covered: secrets in values stored in the database (audit rows redact by key and now by value; user text stored in conversations is stored on purpose); an unknown secret format | pass for the shapes tested |
| 7 | Untrusted data is never instructions (rule 9) | planned `test_injection_fixtures.py` | not run |
| 8 | Dependencies scanned: npm | `npm audit` in `apps/web` on 2026-12-16: 0 vulnerabilities (info 0, low 0, moderate 0, high 0, critical 0; 174 packages) | pass (for that date) |
| 9 | Dependencies scanned: Python | `pip-audit` not installed | not run |
| 10 | Staged copies, never overwrite a user document (rule 7) | existing F05 tests; not re-checked here | not run |
| 11 | FreeCAD not imported into the app venv (rule 8) | existing isolation test in `tests/unit` (F07); not re-run here | not run |
| 12 | Security suite runs in CI | `.github/workflows/security.yml` to be written; cannot be run here | not run |
| 13 | Windows | no machine | not run |
