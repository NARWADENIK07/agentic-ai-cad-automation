# Release checklist

Run from a clean checkout of the release commit, in this order. Every item is a command and what you must see; write the
result next to it in the release notes. Anything you cannot run goes under **Known not run** and is copied into the notes.
Do not tick an item from memory.

## 1. State

| # | Command | Expect |
|---|---|---|
| 1 | `git status --short` | empty |
| 2 | `cat VERSION` | the version you are releasing; `CHANGELOG.md` has a `[<version>]` section with today's date (not "unreleased") |
| 3 | `python -m ruff check .` and `python -m ruff format --check .` | both clean |
| 4 | `python -m pytest -m "not integration and not ollama and not onshape" -q` | all pass; the count is not lower than the previous release's (record both) |
| 5 | `python scripts/doctor.py` | required checks pass |
| 6 | `python scripts/export_openapi.py` then `git diff --stat docs/openapi.json` | no change |
| 7 | `python scripts/gen_capability_matrix.py` then `git diff --stat docs/CAPABILITY_MATRIX.md` | no change (needs FreeCAD) |

## 2. Web (only if `apps/web` changed since the last release)

| # | Command | Expect |
|---|---|---|
| 8 | `cd apps/web && npm ci && npm run build && npm test` | build and unit tests pass |
| 9 | `npx playwright test` | all pass (baselines are Chromium on Linux) |

## 3. Security

| # | Command | Expect |
|---|---|---|
| 10 | `pip install -r requirements-security.txt` then `pip-audit -r requirements.txt --no-deps --disable-pip` (and `-dev`; `-vision` with `--ignore-vuln CVE-2026-137940`) | no vulnerabilities (the ignored one is register item L-01a; re-check whether a fix exists) |
| 11 | `pip-audit -r requirements-knowledge.txt --no-deps --disable-pip --ignore-vuln PYSEC-2026-311 --ignore-vuln PYSEC-2026-3813 --ignore-vuln PYSEC-2026-3814 --ignore-vuln PYSEC-2026-3815` | clean (the four are register item L-01; re-check whether a fix exists) |
| 12 | `cd apps/web && npm audit --audit-level=high` | 0 |
| 13 | `python -m pytest tests/security -q` | all pass |
| 14 | review `docs/plan/security/KNOWN_LIMITATIONS.md` | no item closed or opened silently |

## 4. Packaging

| # | Command | Expect |
|---|---|---|
| 15 | `python scripts/clean_install_test.py` | `PASS` on every line; `docs/release/CLEAN_INSTALL_REPORT.md` rewritten (commit it) |
| 16 | `python -m pytest tests/e2e/test_examples.py -q` | all pass with FreeCAD 1.1 or newer |
| 17 | `python -m pytest tests/e2e/test_clean_install.py -m integration -q` | pass (needs Docker) |
| 18 | read the FreeCAD version in the clean-install report | state it in the notes; if it is below 1.1 say that drawings are refused (assemblies too below 1.0) |

## 5. Tag and publish

| # | Command | Expect |
|---|---|---|
| 19 | `git tag -a v<version> -m "CAD Studio <version>"` | tag equals `v` + the `VERSION` file |
| 20 | write the release notes | contract version (`docs/plan/CONTRACTS.md`), migration heads added, changes from the changelog, **Known not run** |
| 21 | back up note | tell users to back up the data volume before upgrading (migrations only go forward) |

## Known not run (copy into every beta release until closed)

Windows and macOS; the desktop package on a real display; a real language model on real prompts; live Onshape; SOLIDWORKS
(no adapter); PostgreSQL beyond migrations; CI coverage of FreeCAD, web and optional-package tests; an external penetration test; FreeCAD versions
other than 1.1.4 (all features) and 1.0.0 (plate, bracket, assemblies; drawings refused).

## Support and diagnostics

Users send: `python scripts/doctor.py` output, the version, the error code and correlation id, and the last log lines (see
`docs/user/TROUBLESHOOTING.md`). Triage: reproduce with the example closest to the report (`examples/`), then check the
FreeCAD version first.
