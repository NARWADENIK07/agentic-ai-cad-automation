# AUDIT — F00 repository baseline

Written by F00 on 2026-12-14 (branch `feature/F00-baseline-audit`). Facts about the code as it was found. Status values: `working` (exercised by a passing test on the real path), `partial` (works with a known gap), `broken` (fails when run), `unknown` (not exercised).

## 1. Baseline before any F00 change

| Item | Value |
|---|---|
| Branch / commit | `main` at `b23553c docs: add build plan`, working tree clean |
| Full suite, FreeCAD present | `.venv/bin/python -m pytest -q` → **95 passed, 1 warning in 6.06s** |
| Full suite, FreeCAD hidden (`env -i PATH=/usr/bin:/bin`) | **14 failed, 81 passed, 1 warning in 0.38s** (list in §4) |
| Bare `pytest` binary | collection error: `ModuleNotFoundError: No module named 'cad_engine'` |
| `python scripts/test_cad_executor.py` | `ModuleNotFoundError: No module named 'cad_engine'` (script dir on `sys.path`, not project root) |
| Lint, `ruff check .` with ruff 0.17.7 defaults | 36 findings (24 I001, 4 F401, 3 F811, 1 B017, 1 UP035, 1 UP007, 1 PIE807, 1 RUF022) |
| Lint, pyflakes subset `E4,E7,E9,F` | 7 findings (3 unused `CADExecutionError` imports, 1 stray `from unittest import result` causing 3 F811, 1 unused `unittest.result`) |
| Format, `ruff format --check .` | 38 files would be reformatted, 18 already formatted |

## 2. Environment (measured)

| Item | Value | Source |
|---|---|---|
| OS | Linux 7.0.0-48-generic (development machine per CLAUDE.md is Windows; **not verified on Windows**) | `uname` |
| App venv | `.venv`, Python **3.14.4** (`/usr/bin/python3.14`), `include-system-site-packages = false` | `.venv/pyvenv.cfg` |
| FreeCAD executable | `/snap/bin/freecad.cmd` (Snap launcher; resolved via `PATH`, `find_freecad_cmd` keeps the launcher path) | `backend/app/core/environment_check.find_freecad_cmd` |
| FreeCAD version | **1.1.4** (Revision 44227 +813) | `freecad.cmd --version` |
| FreeCAD bundled Python | **3.12.3** | `freecad.cmd -c "import sys, FreeCAD; ..."` |
| Git | git 2.53.0 | `git --version` |
| Dependency resolution on venv Python | `pip install --dry-run sqlalchemy alembic langgraph PySide6` **succeeded** (SQLAlchemy 2.1.10, alembic 1.20.1, langgraph 1.3.3, PySide6 6.12.1 with cp314 wheels). fastapi 0.166.0, pydantic 2.14.4 already installed. **No ADR needed for the Python version.** | `pip install --dry-run` |
| Stray file | `/home/dark-nik/agentic-ai-cad-automation/` is an older checkout (Dec 11) outside this repo with its own `scripts/freecadcmd` wrapper. Not used by this repo. | `ls` |

## 3. File-by-file table

### `cad_engine/` (new packages from the plan are not created yet)

| Path | Purpose | Public API | Covering tests | Status |
|---|---|---|---|---|
| `cad_engine/__init__.py` | package marker | — | — | working |
| `cad_engine/executor/cad_executor.py` | Runs a FreeCAD macro in a subprocess, saves a JSON log under `output/logs` | `CADExecutor(freecad_cmd, timeout_seconds).run_macro(macro_path, arguments)`, `CADExecutionError` | all `freecad` tests (indirect) | partial: returns no `log_file` key (see §5 issue 1) |
| `cad_engine/executor/__init__.py` | package marker | — | — | working |
| `cad_engine/registry/operation_registry.py` | Name → handler dispatch for creation operations | `OperationRegistry`, `operation_registry`, `OperationRegistryError`; `list_operations()`, `get_handler()`, `execute()` | `test_operation_registry.py` (7 tests) | working |
| `cad_engine/registry/document_action_registry.py` | Name → handler dispatch for actions on existing `.FCStd` | `DocumentActionRegistry`, `document_action_registry`, `DocumentActionRegistryError`; `list_actions()`, `execute()` | `test_document_action_registry.py` (10 tests) | working |
| `cad_engine/registry/__init__.py` | re-exports both registries | — | used by tests | working |
| `cad_engine/service/cad_service.py` | Service boundary used by the API | `CADService`, `cad_service`, `CADServiceError`; `create_model`, `inspect_document`, `append_pad`, `append_pocket`, `list_operations`, `list_document_actions`, `list_documents` | `test_cad_service.py` (10 tests), `test_api.py` | working |
| `cad_engine/service/__init__.py` | re-exports service | — | — | working |
| `cad_engine/validators/operation_validator.py` | Discriminated-union validation of creation payloads | `CADOperation`, `validate_operation()` | `test_operation_schema.py` | working |
| `cad_engine/validators/__init__.py` | package marker | — | — | working |
| `cad_engine/schemas/operation.py` | Pydantic v2 models for all operations, sketch geometry and constraints | `CreateBoxOperation`, `CreateCylinderOperation`, `CreateSphereOperation`, `CreateConeOperation`, `CreateSketchOperation`, `CreatePadOperation`, `CreatePocketOperation`, `AppendPadOperation`, geometry and constraint models | `test_operation_schema.py`, `test_sketch_schema.py`, `test_sketch_constraints.py`, `test_pocket_schema.py`, `test_append_pad_schema.py` | working (cone models lack `strict=True`, see §5 issue 2) |
| `cad_engine/schemas/__init__.py` | package marker | — | — | working |
| `cad_engine/operations/create_box.py` | Creates a box `.FCStd` via `create_box.FCMacro` | `create_box(operation, executor, output_name)`, `BoxCreationError` | `test_create_box.py` (FreeCAD) | working |
| `cad_engine/operations/create_cylinder.py` | Creates a cylinder | `create_cylinder(...)`, `CylinderCreationError` | `test_create_cylinder.py` (FreeCAD) | working |
| `cad_engine/operations/create_sphere.py` | Creates a sphere | `create_sphere(...)`, `SphereCreationError` | `test_create_sphere.py` (FreeCAD) | working |
| `cad_engine/operations/create_cone.py` | Creates a cone | `create_cone(...)`, `ConeCreationError` | `test_create_cone.py` (FreeCAD) | working |
| `cad_engine/operations/create_sketch.py` | Creates a sketch with geometry and constraints | `create_sketch(...)`, `SketchCreationError` | `test_create_sketch.py` (3 FreeCAD tests) | working |
| `cad_engine/operations/create_pad.py` | Creates a document with one rectangular Pad | `create_pad(...)`, `PadCreationError` | `test_create_pad.py` (FreeCAD) | working |
| `cad_engine/operations/create_pocket.py` | Creates a Pad with a Pocket | `create_pocket(...)`, `PocketCreationError` | `test_create_pocket.py` (FreeCAD) | working |
| `cad_engine/operations/__init__.py` | package marker | — | — | working |
| `cad_engine/document_manager/manager.py` | Lists, inspects and modifies existing documents; keeps `.FCStd` and `.STEP` in step, with backups and rollback | `DocumentManager`: `list_documents()`, `inspect_document()`, `apply_pad()`, `apply_pocket()`; `DocumentManagerError` | `test_document_manager.py` (6 tests, 3 FreeCAD), `test_append_pad.py` (2 FreeCAD) | working |
| `cad_engine/document_manager/__init__.py` | package marker | — | — | working |
| `cad_engine/macros/create_box.FCMacro`, `create_cylinder.FCMacro`, `create_sphere.FCMacro`, `create_cone.FCMacro`, `create_sketch.FCMacro`, `create_pad.FCMacro`, `create_pocket.FCMacro` | FreeCAD macros run by the creation operations (purpose from file name) | executed through `CADExecutor` | matching FreeCAD tests | working |
| `cad_engine/macros/append_pad.FCMacro`, `append_pocket.FCMacro` | Modify an existing document (purpose from file name) | executed by `DocumentManager` | `test_append_pad.py`, `test_document_manager.py` | working |
| `cad_engine/macros/manage_document.FCMacro` | Inspects a document (purpose from file name) | executed by `DocumentManager.inspect_document` | `test_document_manager.py::test_inspect_existing_freecad_document` | working |
| `cad_engine/macros/smoke_test.FCMacro` | Smoke test macro | executed by `scripts/smoke_test.py` | `scripts/smoke_test.py` | working |

### `backend/app/`

| Path | Purpose | Public API | Covering tests | Status |
|---|---|---|---|---|
| `backend/__init__.py`, `backend/app/__init__.py`, `backend/app/core/__init__.py` | package markers | — | — | working |
| `backend/app/api.py` | **The FastAPI application.** Routes: `GET /health`, `GET /operations`, `GET /document-actions`, `GET /documents`, `POST /models`, `GET /documents/inspect`, `POST /documents/pad`, `POST /documents/pocket` | `app` | `test_api.py` (24 tests, service mocked) | working |
| `backend/app/main.py` | **Command-line entry point**, not the API. `python -m backend.app.main doctor [--json]` | `main()`, `doctor()` | none (checked manually: `READY 0 / 4`, exit 0) | working |
| `backend/app/core/environment_check.py` | Environment probes shared by the executor, the doctor and the CLI | `PROJECT_ROOT`, `OUTPUT_DIR`, `find_freecad_cmd()`, `check_python()`, `check_git()`, `check_freecad()`, `check_output_directory()`, `run_environment_check()` | indirect (FreeCAD tests, `tests/unit/test_doctor.py`) | working |

Import-time side effects (note only, not changed): importing `cad_engine.registry` or `cad_engine.service` constructs a `DocumentManager` and therefore a `CADExecutor`, which resolves FreeCAD and creates `output/`.

### `scripts/`

| Path | Purpose | Public API | Covering tests | Status |
|---|---|---|---|---|
| `scripts/doctor.py` | **New in F00.** Health check: Python, git, FreeCAD path and version, output directory, required and optional packages, optional services. `--json`. Exit 1 only for required failures | `build_report()`, `main(argv)` | `tests/unit/test_doctor.py` (11 tests) | working |
| `scripts/smoke_test.py` | **Renamed from `scripts/test_cad_executor.py` (F00).** Runs `smoke_test.FCMacro` through `CADExecutor` and asserts the success marker and the `.FCStd` output | `main()` | run manually: `ALL EXECUTOR TESTS PASSED`, exit 0 | working after F00 fixes (§4) |

### `tests/` (existing; flat layout kept, see §5 issue 4)

| Path | Tests | Marker | Covers | Status |
|---|---|---|---|---|
| `tests/conftest.py` | — | — | **New in F00.** Skips `freecad` tests when FreeCAD is absent; tags the rest `unit` | working |
| `tests/test_api.py` | 24 | unit | `backend/app/api.py` with mocked service | working |
| `tests/test_cad_service.py` | 10 | unit | `cad_service` | working |
| `tests/test_document_action_registry.py` | 10 | unit | document action registry | working |
| `tests/test_operation_registry.py` | 7 | unit | operation registry | working |
| `tests/test_operation_schema.py` | 6 | unit | creation schemas and validator | working |
| `tests/test_sketch_schema.py` | 7 | unit | sketch schemas | working |
| `tests/test_sketch_constraints.py` | 7 | unit | sketch constraint schemas | working |
| `tests/test_pocket_schema.py` | 4 | unit | pocket schema | working |
| `tests/test_append_pad_schema.py` | 3 | unit | append-pad schema | working |
| `tests/test_document_manager.py` | 6 (3 freecad) | mixed | `DocumentManager` list, inspect, pocket, rollback | working |
| `tests/test_append_pad.py` | 2 | freecad | `DocumentManager.apply_pad` and rollback | working |
| `tests/test_create_box.py` | 1 | freecad | `create_box` | working |
| `tests/test_create_cylinder.py` | 1 | freecad | `create_cylinder` | working |
| `tests/test_create_sphere.py` | 1 | freecad | `create_sphere` | working |
| `tests/test_create_cone.py` | 1 | freecad | `create_cone` | working |
| `tests/test_create_sketch.py` | 3 | freecad | `create_sketch` | working |
| `tests/test_create_pad.py` | 1 | freecad | `create_pad` | working |
| `tests/test_create_pocket.py` | 1 | freecad | `create_pocket` | working |
| `tests/unit/test_doctor.py` | 11 (1 freecad) | unit / freecad | `scripts/doctor.py` | working |
| `tests/unit/test_contract_c5_names.py` | 5 | unit | C5 name mapping (ADR D-010) | working |

## 4. Test baseline and changes made by F00

### Final numbers (after F00)

| Command | Result |
|---|---|
| `python -m pytest -m "not freecad and not integration"` (FreeCAD present) | 96 passed, 15 deselected (verified in §6) |
| `python -m pytest -m freecad` (FreeCAD present) | 15 passed |
| `python -m pytest -m "not freecad and not integration"` with FreeCAD hidden | 96 passed |
| `python -m pytest -m freecad` with FreeCAD hidden | 15 skipped |
| `pytest` (bare binary) | collects and runs (pythonpath set in `pyproject.toml`) |
| `python scripts/doctor.py` | READY, exit 0 |
| `python scripts/doctor.py` with `FREECAD_CMD` pointing to a missing file | NOT READY, exit 1 |
| `python scripts/smoke_test.py` | `ALL EXECUTOR TESTS PASSED`, exit 0 |
| `python -m ruff check .` | All checks passed (rules `E4,E7,E9,F`) |

### Failures found in the baseline (verbatim names; FreeCAD hidden)

All 14 fail with `cad_engine.executor.cad_executor.CADExecutionError: Could not start FreeCAD: [Errno 2] No such file or directory: 'None'`. Cause: `find_freecad_cmd()` returns `None` and the executor passes it to `subprocess`. They are correct when FreeCAD is present and are now marked `freecad` (skipped when absent).

- `tests/test_append_pad.py::test_append_pad_to_existing_document`
- `tests/test_append_pad.py::test_failed_pad_preserves_original_document`
- `tests/test_create_box.py::test_create_box_with_freecad`
- `tests/test_create_cone.py::test_create_cone_with_freecad`
- `tests/test_create_cylinder.py::test_create_cylinder_with_freecad`
- `tests/test_create_pad.py::test_create_pad_with_freecad`
- `tests/test_create_pocket.py::test_create_pocket_with_freecad`
- `tests/test_create_sketch.py::test_create_sketch_with_freecad`
- `tests/test_create_sketch.py::test_create_rectangle_sketch_with_freecad`
- `tests/test_create_sketch.py::test_create_constrained_rectangle_with_freecad`
- `tests/test_create_sphere.py::test_create_sphere_with_freecad`
- `tests/test_document_manager.py::test_inspect_existing_freecad_document`
- `tests/test_document_manager.py::test_append_pocket_to_existing_document`
- `tests/test_document_manager.py::test_failed_pocket_preserves_original_document`

No test failed while FreeCAD was present.

### Changes F00 made (all packaging, test config, scripts or docs; no CAD behavior change)

1. `pyproject.toml` (new): ruff `select = E4,E7,E9,F`; pytest `testpaths = tests`, `pythonpath = .`, the five markers.
2. `requirements-dev.txt` (new): `-r requirements.txt` and `ruff==0.17.7`.
3. `tests/conftest.py` (new): skip `freecad` tests without FreeCAD; auto-mark the rest `unit`.
4. `@pytest.mark.freecad` on the 14 tests in §4 "Failures found". Added `import pytest` where it was missing (`test_append_pad.py`, `test_create_cone.py`, `test_create_cylinder.py`, `test_create_sketch.py`, `test_create_sphere.py`).
5. Lint: removed unused `CADExecutionError` imports from `create_cylinder.py`, `create_pocket.py`, `create_sketch.py`; removed `from unittest import result` from `tests/test_create_sketch.py`.
6. `scripts/test_cad_executor.py` renamed to `scripts/smoke_test.py` (name required by F00 spec). Added the project root to `sys.path` so it runs directly. Changed `report["log_file"]` to `report.get("log_file", "not recorded in report")`, because `CADExecutor.run_macro` never returns that key and the script raised `KeyError`.
7. `scripts/doctor.py` (new) and `tests/unit/test_doctor.py` (new).
8. `tests/unit/test_contract_c5_names.py` (new) and ADR D-010 for the C5 mapping, which is also written into `CONTRACTS.md` §C5.

## 5. Open issues found (not fixed in F00)

| # | Issue | Severity | Planned fix |
|---|---|---|---|
| 1 | `CADExecutor.run_macro` saves its log but never returns `log_file`. `create_box` builds its error text from `report.get('log_file')`, so users see `Check log: None`. | low | F02 (executor hardening) |
| 2 | `ConeParameters` and `CreateConeOperation` lack `strict=True`; every other creation schema has it. | low | F01 or F02 |
| 3 | Ruff runs only `E4,E7,E9,F`. The default rule set gives 36 findings, mostly import sorting (I001), plus bugbear, pyupgrade and RUF022. | low | separate chore once the code is stable |
| 4 | Tests are flat in `tests/`, not in the `unit/ adapters/ agent/ api/ e2e/` layout from CLAUDE.md. Moving them is out of F00 scope. | low | move each folder as its feature is built |
| 5 | Test runs write real `.FCStd`, `.STEP` and `.FCBak` files into `output/` (218 files at F00 start). `output/` is git-ignored. | low | F05 (staging and revisions) |
| 6 | Formatting is not enforced: `ruff format --check .` would reformat 38 files. The CLAUDE.md format command would rewrite all of them. | low | dedicated formatting commit, not in a feature |
| 7 | `DocumentManager.apply_pad` and `apply_pocket` duplicate about 150 lines of logic. | medium | F05 |
| 8 | Import-time side effects: `document_action_registry` and `cad_service` construct `DocumentManager` → `CADExecutor` at import, which resolves FreeCAD and creates `output/`. | low | F01 (core) or F11 (persistence) |
| 9 | Not verified on Windows, the development machine per CLAUDE.md. `find_freecad_cmd` has Windows paths but they were not exercised. | medium | first session on Windows: run `python scripts/doctor.py` |
| 10 | `AppendPadOperation` is not in the creation union (`CADOperation`), so `/models` cannot create an append-pad. Intentional, but undocumented. | low | F03 |
| 11 | `add_pad` and `add_pocket` (C5) have no single name: they map to `create_*` and `append_*` (D-010). | low | F03 decides |
| 12 | Stray older checkout at `/home/dark-nik/agentic-ai-cad-automation/` (own `scripts/freecadcmd` wrapper). Not used here. | low | none |
| 13 | `CLAUDE.md` says `python -m ruff format .` is the format command. It is not clean (issue 6). | low | correct when issue 6 is resolved |

## 6. Verification evidence (F00 final, run 2026-12-14 on the final tree)

| # | Command | Result |
|---|---|---|
| A | `.venv/bin/python -m pytest -m "not freecad and not integration" -q` | 96 passed, 15 deselected |
| B | `.venv/bin/python -m pytest -m freecad -q` | 15 passed |
| C | `.venv/bin/python -m pytest -q` | 111 passed, 1 warning (httpx deprecation from `starlette.testclient`; pre-existing) |
| D | `env -i HOME=$HOME PATH=/usr/bin:/bin .venv/bin/python -m pytest -m "not freecad and not integration" -q` (FreeCAD hidden) | 96 passed |
| E | same as B with FreeCAD hidden | 15 skipped, exit 0 |
| F | `.venv/bin/pytest -q` (bare binary) | 111 passed |
| G | `.venv/bin/python scripts/doctor.py` | exit 0, READY |
| H | `FREECAD_CMD=/nope .venv/bin/python scripts/doctor.py` | exit 1, NOT READY |
| I | `.venv/bin/python scripts/smoke_test.py` | `ALL EXECUTOR TESTS PASSED`, exit 0 |
| J | `.venv/bin/python -m ruff check .` | All checks passed |

`--json` output is parsed by `tests/unit/test_doctor.py::test_json_report_has_stable_shape` and by `test_cli_json_output_is_parseable_in_a_subprocess`.

The C1 error envelope does not apply to `scripts/doctor.py`. It is a diagnostic report, not a service call, so its failures are `checks[]` entries with `status: FAIL`, not C1 errors.
