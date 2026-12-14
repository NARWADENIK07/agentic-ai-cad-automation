# F00 — Repository baseline and audit

| | |
|---|---|
| Phase | 1 CAD core |
| Depends on | none |
| Spec depth | detailed |
| Branch | `feature/F00-baseline-audit` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F00`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Know exactly what exists and what passes before anything changes. Produce an audit, one runnable test command, a doctor script and the first CODEMAP. No feature work.

## 2. Read first

- Repo root: file tree, `pyproject.toml` / `requirements.txt`, `README.md`
- Every Python file in `cad_engine/`, `backend/app/`, `scripts/`, `tests/`
- Any earlier spec files in `docs/`

## 3. Build

- Record the baseline: current branch, `git log -1`, `git status`. Create branch `chore/baseline`.
- Write `docs/plan/AUDIT.md`: file-by-file table (path, purpose, public API, covering tests, status working/partial/broken/unknown) for every module in `cad_engine/`, `backend/app/`, `scripts/`, `tests/`.
- Run the full test suite. Record the exact command, counts, and every failure verbatim under 'Test baseline' in AUDIT.md. Do not fix failures in this feature, except the minimum needed to make tests collectable (for example `ModuleNotFoundError: No module named 'cad_engine'` solved by packaging, an editable install or `conftest.py`). List each such fix.
- Verify the FreeCAD path end to end: locate `freecadcmd`, run the existing smoke test, confirm an `.FCStd` file is produced. Record executable path, FreeCAD version and FreeCAD's bundled Python version.
- Record the app venv Python version. Check that fastapi, pydantic v2, sqlalchemy, alembic, langgraph and PySide6 install on it. If any do not, write an ADR recommending a Python version and stop for the user's decision.
- Add `scripts/doctor.py`: checks Python, required packages, git, FreeCAD executable and version, workspace/output directory writable. PostgreSQL, Redis and Ollama are reported as optional. `--json` flag. Non-zero exit only for required failures.
- Configure tooling in `pyproject.toml`: ruff, and pytest with markers `unit`, `freecad`, `integration`, `ollama`, `slow`. Existing FreeCAD-dependent tests get the `freecad` marker and skip cleanly when FreeCAD is absent.
- Keep the existing smoke test as `scripts/smoke_test.py` (regression check).
- Fill `docs/plan/CODEMAP.md` from the audit, fill PROGRESS.md → Environment facts, correct the default commands in `CLAUDE.md` if they differ, and record existing operation names under CONTRACTS C5 (existing names win).

## 4. Out of scope (do not build)

- Refactoring, renaming or moving modules
- Fixing failing tests beyond making them collectable
- New operations or features

## 5. Contracts touched

None changed. Only the C5 name mapping may be filled in.

## 6. Tests required

- `python -m pytest -m "not freecad and not integration"` runs without import errors on a machine without FreeCAD
- `python scripts/doctor.py` prints a readable report; exit code is correct when the FreeCAD path is deliberately wrong (test it)
- `python scripts/doctor.py --json` output parses and is covered by a test

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] `AUDIT.md` complete, including test baseline numbers
- [ ] One documented command runs the unit tests
- [ ] `doctor.py` works and is tested
- [ ] PROGRESS.md Environment facts filled in with real values
- [ ] CODEMAP.md filled
- [ ] The diff shows only packaging, test config, scripts and docs. No behavior change to CAD code
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Exact test commands and baseline pass/fail counts
- Failing tests by id with suspected cause
- FreeCAD executable path, version, bundled Python version
- App Python version and any ADR raised

Facts only. Full table: `docs/plan/AUDIT.md`.

**Commands (run from repo root, with `.venv/bin/python` on Linux or `.venv\Scripts\python` on Windows):**
- Unit tests, no FreeCAD needed: `python -m pytest -m "not freecad and not integration"` → 96 passed, 15 deselected
- FreeCAD tests: `python -m pytest -m freecad` → 15 passed (skipped when FreeCAD is absent)
- Everything: `python -m pytest` → 111 passed, 1 pre-existing warning (httpx deprecation)
- Lint: `python -m ruff check .` → clean with rules `E4,E7,E9,F` (set in `pyproject.toml`). `ruff format --check .` is **not clean** (38 files); do not run `ruff format .` without a dedicated formatting commit
- Health check: `python scripts/doctor.py` (exit 0 READY; exit 1 when a required item fails; `--json` available)
- FreeCAD regression: `python scripts/smoke_test.py` → `ALL EXECUTOR TESTS PASSED`

**Baseline before F00:** 95 passed with FreeCAD present. With FreeCAD hidden, 14 failed (all FreeCAD-dependent, now marked `freecad`). Bare `pytest` and direct script runs failed to import `cad_engine`; fixed with `pythonpath = ["."]`.

**Environment:** Linux here, app venv Python 3.14.4 (`.venv`). FreeCAD 1.1.4 at `/snap/bin/freecad.cmd` (Snap), bundled Python 3.12.3. fastapi 0.166.0, pydantic 2.14.4, sqlalchemy 2.1.10, alembic 1.20.1, langgraph 1.3.3 and PySide6 6.12.1 all resolve on 3.14. Windows not verified.

**Markers:** `unit` (auto-applied by `tests/conftest.py` to any test without another marker), `freecad`, `integration`, `ollama`, `slow`. Existing tests stay flat in `tests/`; new tests go under `tests/unit/`.

**Gotchas:**
- `CADExecutor.run_macro` returns no `log_file` key. Use `report.get("log_file")`.
- `backend/app/api.py` is the FastAPI app. `backend/app/main.py` is only the doctor CLI.
- `find_freecad_cmd()` falls back to `PATH` even when `FREECAD_CMD` is set. `doctor.py` fails when `FREECAD_CMD` points to a missing file, but the executor does not.
- Tests write real `.FCStd`/`.STEP` files into `output/` (git-ignored).
- Operation names: C5 mapping is in `CONTRACTS.md` and ADR D-010. `add_pad`/`add_pocket` have no single name yet.

**Decisions:** D-010 (C5 mapping: existing names win). No ADR was needed for the Python version.

**Done in F00 (commits on `feature/F00-baseline-audit`):** `pyproject.toml`, `requirements-dev.txt`, `tests/conftest.py`, `scripts/doctor.py`, `scripts/smoke_test.py` (renamed from `test_cad_executor.py`), `tests/unit/test_doctor.py`, `tests/unit/test_contract_c5_names.py`, `docs/plan/AUDIT.md`, CODEMAP, PROGRESS, CONTRACTS C5 mapping.
