# F01 — Core contracts: results, errors, units, IDs, logging

| | |
|---|---|
| Phase | 1 CAD core |
| Depends on | F00 |
| Spec depth | detailed |
| Branch | `feature/F01-core-contracts` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F01`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Create the shared typed foundation every later feature imports: result envelope, error codes, units, identifiers, structured logging and configuration.

## 2. Read first

- `docs/plan/CONTRACTS.md` C1–C4
- `docs/plan/AUDIT.md` (existing result and exception patterns)
- `pyproject.toml`

## 3. Build

- Create package `common/` (adjust location to fit the repo; record it in CODEMAP).
- `common/errors.py`: `ErrorCode` string enum with every code in C2; `CADError` base exception with `code`, safe `message`, `retryable`, `details`; a code → HTTP status table inside the module.
- `common/results.py`: generic `ResultEnvelope[T]` (C1) with `ok()` / `fail()` constructors; the invariant `ok ⇔ error is None` enforced by a validator; `Warning` and `Diagnostics` models.
- `common/units.py`: `Quantity(value, unit)`, canonical mm/deg, conversion for the allowlist in C3, rejection of unknown units, `to_mm()`, `to_deg()`. A missing unit is an error.
- `common/ids.py`: prefixed ID generation and parsing (C4) and correlation ids.
- `common/logging.py`: structured JSON logging carrying correlation_id and operation_id, with a redaction filter for keys such as password, token, api_key, secret, authorization.
- `common/config.py`: pydantic-settings loader reading environment variables and `configs/settings.yaml`. No secrets in YAML.
- `from_legacy_result(...)`: converts the existing executor/service result shape into `ResultEnvelope` without changing legacy callers.
- Update CONTRACTS.md so field names match the code exactly.

## 4. Out of scope (do not build)

- Changing executor or API behavior
- Database code
- Anything that imports FreeCAD or FastAPI

## 5. Contracts touched

Implements C1–C4. Wording in CONTRACTS.md may be refined; fields may not be renamed without an ADR.

## 6. Tests required

- Unit conversion table: in→mm, cm→mm, rad→deg, unknown unit rejected, missing unit rejected, invalid negative length rejected where applicable
- Envelope JSON round trip; invariant violation raises
- Every `ErrorCode` has an HTTP mapping and a retryable default
- Redaction removes secrets from nested log payloads
- Legacy conversion for success and failure samples taken from the audit

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] All tests pass without FreeCAD installed
- [ ] No module in `common/` imports FreeCAD, FastAPI or a database
- [ ] CONTRACTS.md matches the code
- [ ] Every public function is typed
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Import paths for envelope, errors, units, ids
- How to log with a correlation id
- Name of the legacy conversion function

- Package: `common/` at repo root (not `backend/`, so `cad_engine/`, `cad_ir/`, `llm_gateway/` can all import it). Import paths:
  - Errors: `from common.errors import ErrorCode, CADError, http_status, is_retryable_by_default`
  - Envelope: `from common.results import ResultEnvelope, ErrorInfo, Diagnostics, Warning, from_legacy_result`
  - Units: `from common.units import Quantity, parse_quantity`
  - IDs: `from common.ids import IdPrefix, new_id, parse_id, new_correlation_id`
  - Logging: `from common.logging import configure_logging, get_logger, log_context, redact`
  - Config: `from common.config import AppSettings, load_settings, Tolerances`
- Success: `ResultEnvelope.ok_result(data)`. Failure: `ResultEnvelope.fail(ErrorCode.X, "safe text")` or `ResultEnvelope.from_error(cad_error)`. There is no `ok()` method, because `ok` is the field name.
- Legacy conversion: `from_legacy_result(report, operation_id=..., adapter_id=..., correlation_id=...)`. It accepts the `CADExecutor.run_macro` report dict. It does not accept `CADServiceError`, which the service still raises.
- Logging with a correlation id: call `configure_logging()` once at process start. Then `with log_context(correlation_id=cid, operation_id=op): get_logger(__name__).info("msg", extra={"fields": {...}})`. Keys named like password/token/api_key/secret/authorization are redacted at any depth.
- Settings: `load_settings()`. Precedence is init > `CADSTUDIO_*` env (nested with `__`) > `configs/settings.yaml` > defaults. Override the YAML path with `CADSTUDIO_CONFIG_FILE`.
- Units: `Quantity(value=, unit=)` needs an explicit unit. Accepted: mm cm m in ft (length), deg rad (angle). `to_mm(allow_negative=False)` rejects negative sizes.
- Gotchas: nothing in the app calls `configure_logging()` or `load_settings()` yet; the executor and service still print and return their old shapes (F02 and later). PyYAML 6.0.4 is pinned in `requirements.txt`.
- Tests: `tests/unit/test_common_*.py`, 100 tests. 196 non-FreeCAD tests in the whole suite.
- ADRs: D-011 (naming, HTTP table, redaction), D-012 (PyYAML).
