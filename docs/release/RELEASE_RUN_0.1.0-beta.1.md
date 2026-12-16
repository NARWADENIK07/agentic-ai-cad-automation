# Release checklist run: 0.1.0-beta.1

Run on 2026-12-16 on the F31 commit, Linux, Python 3.14.4, FreeCAD 1.1.4 (host, Snap) and 1.0.0 (container). Items as numbered in
`RELEASE_CHECKLIST.md`.

| # | Result |
|---|---|
| 1 | `git status --short` empty before the run (the changelog date was set after item 2, in the release commit) |
| 2 | `VERSION` = `0.1.0-beta.1`; `CHANGELOG.md` section dated 2026-12-16 |
| 3 | `ruff check .` clean; `ruff format --check .` clean |
| 4 | `python -m pytest -m "not integration and not ollama and not onshape" -q`: **1945 passed, 6 skipped, 6 deselected** in 393.8 s. Previous release: none. Baseline at the start of F31: 1882 passed, 5 skipped, 5 deselected. Collected ids compared against tag `F30-done`: **0 removed, 64 added** (63 pass, 1 skip: the docs test with no marker-free `run` block) |
| 5 | `python scripts/doctor.py`: passes on the host (FreeCAD 1.1.4); inside the image it passes except `Git`, expected |
| 6 | `export_openapi.py`: no diff |
| 7 | `gen_capability_matrix.py` (host FreeCAD 1.1.4): no diff |
| 8, 9 | **Not run:** no file under `apps/web` changed in F31 (Vitest, Playwright last run in F27) |
| 10 | `pip-audit` on `requirements.txt`, `-vision`, `-dev`: no known vulnerabilities |
| 11 | `requirements-knowledge.txt` with the four ignores: no known vulnerabilities, 5 ignored rows (L-01; still no fixed chromadb version known to the audit) |
| 12 | `npm audit --audit-level=high`: found 0 vulnerabilities |
| 13 | `tests/security`: part of item 4 (all pass) |
| 14 | `docs/plan/security/KNOWN_LIMITATIONS.md` not changed |
| 15 | `scripts/clean_install_test.py`: **PASS** on all 12 checks (`CLEAN_INSTALL_REPORT.md`, image `cadstudio-api`, FreeCAD 1.0.0) |
| 16 | `tests/e2e/test_examples.py`: 9 passed on FreeCAD 1.1.4 (part of item 4) |
| 17 | `tests/e2e/test_clean_install.py -m integration`: **1 passed** in 13 s, run through pytest after the release commit (image layers cached from item 15; a cold build takes about 4 minutes) |
| 18 | FreeCAD in the image is Debian's 1.0.0: assemblies and drawings are refused (`CAPABILITY_UNSUPPORTED`), proven by item 15 |
| 19 | tag `v0.1.0-beta.1` (annotated) on the F31 release commit |

## Known not run (copied from the checklist)

Update after this run (2026-12-16): the CI workflow has since run once on a runner; `dependency-audit` and `clean-install`
passed and the `python` job failed. It passed after a later fix (`6c42cbd`, after this release).

Windows and macOS; the desktop package on a real display or on a machine without the Qt libraries; a real language model
on real prompts; live Onshape; SOLIDWORKS (no adapter); PostgreSQL beyond migrations; the CI workflow on a runner; an
external penetration test; Vitest and Playwright (no web change); FreeCAD versions other than 1.1.4 and 1.0.0.
