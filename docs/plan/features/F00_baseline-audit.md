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

_Not yet written._
