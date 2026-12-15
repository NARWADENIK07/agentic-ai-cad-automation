# F31 — Packaging, documentation and beta (Milestone M7)

| | |
|---|---|
| Phase | 7 Release |
| Depends on | F30 (DONE) |
| Spec depth | detailed |
| Branch | `feature/F31-beta-release` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F31`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M7 Beta.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 0. Facts found in the code (2026-12-16, before building)

- No `Dockerfile`, no `.env.example`, no `examples/` content (folder is empty), no `VERSION`, no changelog. `docker-compose.yml` has one optional service (PostgreSQL profile).
- Docker 29.10.2 is installed and the daemon answers on the dev machine, so a Compose stack and a "clean machine" container test can really run here. **No Windows machine, no Windows packaging test is possible.**
- The API is `uvicorn backend.app.api:app --ws-max-size 1048576` (F19 requires that flag). It does **not** serve `apps/web/dist`; only the desktop gateway does. A browser deployment therefore needs something to serve the built web app.
- The job queue is in-process (F13). There is no separate worker process, and rule 12 forbids Redis or Celery. "Worker" in Compose therefore means the same API process, not a second service.
- FreeCAD must run in its own process (rule 8). In a container this means FreeCAD is installed in the same image and found through `FREECAD_CMD` or `PATH`; it is never imported into the Python venv.
- Environment variables read today: `CADSTUDIO_DATABASE_URL`, `CADSTUDIO_API_WORKSPACE`, `CADSTUDIO_AUTH_MODE`, `CADSTUDIO_AUTH_SECRET`, `CADSTUDIO_REGISTRATION`, `CADSTUDIO_ENVIRONMENT`, `CADSTUDIO_LOG_LEVEL`, `CADSTUDIO_CONFIG_FILE`, `CADSTUDIO_LLM_PROVIDER`, `CADSTUDIO_KNOWLEDGE_EMBEDDER`, `CADSTUDIO_KNOWLEDGE_MODEL`, `CADSTUDIO_DESKTOP_HOME`, `ONSHAPE_ACCESS_KEY`, `ONSHAPE_SECRET_KEY`, `FREECAD_CMD`. `.env.example` must list exactly the ones the code reads (a test greps the code and compares).
- No telemetry client exists in the repo (grep: only an unrelated match in the Chroma store). The telemetry policy is therefore a statement plus a guard test, not a feature.
- `ruff format --check .` reports 394 files. The approved chore (PROGRESS, Open issues, F27 row) must run **first**, as its own commit.
- PyInstaller 6.22.3 is available for the venv's Python 3.14.4; whether it bundles PySide6 6.12 + QtWebEngine correctly is **unknown** and is the first thing the evaluation measures.
- Known gaps from earlier features that F31 does not fix (each goes in the known-limitations page): web card for drawings, pairing UI, knowledge UI, SOLIDWORKS skipped (M6 half), Onshape never run live, Windows never run, CI workflow never executed.

## 1. Goal

A person who has never seen the repo can install CAD Studio, run the flagship request and find help when it fails, from written instructions alone; and a maintainer can cut a tagged beta release from a checklist. Reaches Milestone M7.

## 2. Read first

- `docs/plan/00_MASTER_PLAN.md`
- `docs/plan/CODEMAP.md`
- `docs/CAPABILITY_MATRIX.md`
- `docs/plan/security/KNOWN_LIMITATIONS.md` and `RELEASE_GATE.md` (feed the guide and the checklist)
- `scripts/doctor.py`, `apps/desktop/README.md`, `.github/workflows/security.yml`

## 3. Build (in this order)

0. **Format chore, own commit.** `python -m ruff format .` and nothing else; run the unit suite before and after (same counts). Add `python -m ruff format --check .` to the default commands in CLAUDE.md and the Definition of done, and to `security.yml`. If the formatter changes any non-Python file or any test count differs, stop and report.
1. **Version and changelog.** `VERSION` file (`0.1.0-beta.1`, one line, single source). FastAPI `version`, desktop window title and `GET /diagnostics` read it. `CHANGELOG.md` (Keep a Changelog style, entries from the feature ledger F00 to F31). Policy in `docs/release/VERSIONING.md`: SemVer, `-beta.N` until M7 exit criteria are reviewed by a human, contract version (CONTRACTS 1.x) is separate and stated in the notes, migrations are forward-only and listed per release.
2. **Compose stack** (`Dockerfile`, `docker-compose.yml`, `.env.example`).
   - Image `cadstudio-api`: Python 3.14 slim, requirements pinned from the repo, FreeCAD from the distribution package (version recorded in the build log and checked by `doctor.py` inside the container), runs as a non-root user, workspace and database on a named volume, starts `python -m backend.app.database.migrate` then uvicorn with `--ws-max-size 1048576`. No secrets baked in.
   - Web: the built `apps/web/dist` is copied into the image and served by the API behind `CADSTUDIO_WEB_DIST` (a small static mount, off by default, SPA fallback, `Cache-Control` as the desktop gateway sets). This is a code change and gets unit tests (traversal, missing dist, API routes not shadowed).
   - Services: `api` (always), `postgres` (profile `postgres`, already present, password from `.env`, not the throwaway), `ollama` (profile `ollama`, optional). Existing profile and variables keep working. No Redis, Celery or Chroma server.
   - `CADSTUDIO_AUTH_SECRET` is required in production mode: the container refuses to start without it (already a F14/F30 behavior; test the message and the exit).
   - `.env.example`: every variable above, one comment each, no real value, secrets empty.
3. **Desktop packaging.** Evaluate PyInstaller (one-folder), Briefcase and "ship the venv with a launcher script". Measure on this machine: build time, size, does the shell start offscreen and does it reach `/health` of a bundled or external API. Record the choice, the measurements and what was **not** measured in a new ADR (`D-04x`). Build target is Linux here; a Windows spec file is written but marked untested. Code signing and auto-update stay out. Script: `scripts/build_desktop.py` (Python, `pathlib`, no bash).
4. **Clean-machine install test.** `scripts/clean_install_test.py` builds the Compose image or the packaged folder, starts it in a container with no repo, no venv and no host Python mounted, registers a user over HTTP, runs the flagship request with the `MockAdapter`/FreeCAD adapter as available, and checks the revision and STEP file. Output is a short report in `docs/release/CLEAN_INSTALL_REPORT.md` with date, image digest, FreeCAD version and the exact commands. A Windows clean-machine test is **not** possible here and is listed as not run.
5. **Docs** under `docs/user/`: `QUICK_START.md` (Compose path first, desktop second, from source third; each step has the expected output), `USER_GUIDE.md` (chat, approval, projects, revisions, change requests, import/export, drawings, assemblies, knowledge, workflows and batches, bridge; with the honest status of each: what is API-only), `TROUBLESHOOTING.md` (one section per `doctor.py` check and per C2 error code a user can see; each says cause, what to do, what to send), `KNOWN_LIMITATIONS.md` (user-facing digest of the security register, F28 Onshape caveat, F29 skip, untested platforms). Every command in these files is run by a test that extracts fenced blocks marked `<!-- run -->` (skipped for ones needing Docker or FreeCAD, with markers).
6. **Examples** under `examples/`, each with `README.md`, an input (request text or workflow JSON), `run.py` using public interfaces only, and `expected.json` (volumes, bounding box, hole centers; tolerances stated). Four: `mounting_plate` (the flagship), `bracket` (L-bracket: two pads, holes, a fillet; uses only operations the capability matrix marks native for FreeCAD), `two_part_assembly` (F23 flow: two parts, a fixed and a slider joint, interference check), `drawing_roundtrip` (part -> F24 drawing -> F25 read-back with confirmation -> same dimensions). Values come from the example input, never invented by the script (rule 5). Expected numbers are measured once on FreeCAD and committed with the date.
7. **Release checklist and telemetry policy** under `docs/release/`: `RELEASE_CHECKLIST.md` (every item a command and an expected result; includes re-running `pip-audit`, `npm audit`, the full suite, the clean-install test, the examples, tag and changelog steps, and a "known not run" section that must be copied into the release notes), `TELEMETRY.md` (default off; nothing is sent; if ever added it is opt-in, contains no engineering content, no file names and no user text; today none exists). A guard test fails if a known analytics package is added to any requirements file or `package.json`.
8. **M7 close-out.** Run the whole checklist once. Tag `v0.1.0-beta.1` (annotated, on the F31 commit; tag `F31-done` as in earlier features). Update PROGRESS (M7 reached **with the listed caveats**), CODEMAP, DECISIONS, and the README (replace the stale "Phase 1" status with a link to the quick start).

## 4. Out of scope (do not build)

- Auto-update service
- Commercial licensing and billing
- Code signing, MSI/DMG installers, app-store packaging
- A separate worker process, Redis, Celery, Kubernetes or Helm charts
- New product features, new UI screens (the web card for drawings, pairing UI and knowledge UI stay in Open issues)
- Fixing known limitations (L-01 to L-22); they are documented, not changed
- Running anything against live Onshape or SOLIDWORKS

## 5. Contracts touched

None. `VERSION` and the static mount are not part of C1 to C21. If `GET /diagnostics` gains a `version` field, that is an additive field: check C11 first; if it needs a contract note, stop and write an ADR (rule 10) before adding it.

## 6. Tests required

- `tests/unit/test_release_files.py`: `VERSION` format; `.env.example` lists every `CADSTUDIO_*`/`ONSHAPE_*`/`FREECAD_CMD` name the code reads, and nothing else; no real secret value; Compose file parses and every service has the expected profile; Dockerfile has a non-root `USER` and no `COPY .env`; no analytics dependency; every doc link resolves; every `<!-- run -->` block is accepted by a runner.
- `tests/api/test_web_static.py`: static mount on and off, traversal refused, SPA fallback, `/api/v1` and legacy routes not shadowed, missing dist gives a clear startup message.
- `tests/e2e/test_examples.py` (marker `freecad`): each example's `run.py` passes against `expected.json` within the stated tolerance; the same examples run with the MockAdapter where the adapter supports the operations (marker-free).
- `tests/e2e/test_clean_install.py` (marker `integration`, needs Docker): builds the image, starts it, runs the flagship over HTTP, asserts revision and STEP hash. Not part of the default run.
- Existing suites unchanged: baseline before F31 is 1882 passed + 5 skipped (`not integration and not ollama and not onshape`, includes FreeCAD); the format chore must not change it.

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL or Docker, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] Format chore committed alone; `ruff format --check .` clean and part of the gates
- [x] `VERSION`, `CHANGELOG.md`, versioning policy in place; version shown by the API and the shell
- [x] `docker compose up` on a clean checkout (with a filled `.env`) starts the API and web app; the flagship plate (as a workflow, no model) runs through it (evidence: `CLEAN_INSTALL_REPORT.md`; the chat flagship needs a model server and was not run)
- [x] Desktop packaging choice recorded in an ADR (D-043) with measurements; the packaged build starts, serves the app and proxies the API on Linux (Windows, clean machine and a real display not run). It is the window only, not a server
- [x] Four examples run on FreeCAD 1.1.4 within tolerance (plate and bracket also on the image's 1.0.0; assembly and drawing refused there by design); the plate flow also runs on the MockAdapter (flow only)
- [x] Quick start, user guide, troubleshooting and limitations written; commands in them are executed by tests
- [x] Release checklist and telemetry policy written; checklist executed once with results recorded
- [x] Tag `v0.1.0-beta.1` and `F31-done` (set in the release commit)
- [x] Milestone M7 recorded in PROGRESS.md with the caveats (no Windows, no live Onshape, no SOLIDWORKS, CI never run, no external pen test)
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Release procedure
- Support and diagnostics workflow

**Release procedure:** `docs/release/RELEASE_CHECKLIST.md` (21 items; the run for 0.1.0-beta.1 is `docs/release/RELEASE_RUN_0.1.0-beta.1.md`). Tag is `v` + the `VERSION` file.

**Support and diagnostics workflow:** users send `python scripts/doctor.py`, the version, the error code with correlation id and recent log lines (`docs/user/TROUBLESHOOTING.md`); triage by running the closest example, FreeCAD version first.

**What changed outside the plan (all in ADR D-042, D-043):**
- FreeCAD version gate in `cad_adapters/freecad/adapter.py`: assembly and drawing operations are `unsupported` when the probe's version parses and is below 1.1. Reason: the Debian package (1.0.0) did not solve assembly joints while validation passed; drawing views had no edges.
- `apps/desktop/main.py::_default_dist` uses the PyInstaller bundle folder when frozen.
- `GET /api/v1/diagnostics` has an additive `version`. The desktop window title is unchanged (tests pin it); the version is in the About box.

**Corrections to this spec made while building:** `/diagnostics` needs a login (the image healthcheck uses `/api/v1/health`); the app does **not** refuse to start without `CADSTUDIO_AUTH_SECRET` (it keeps a random one in the workspace), Compose does, by `${VAR:?}`; the examples use a workflow over HTTP for the plate (no model) and the adapter directly for the other three; the assembly example builds a fixed and a slider assembly separately (two joints on one pair conflict).

**Gotchas:** `/app/output` in the image is not on the volume (legacy path is hardcoded). `.env.example` is untracked-safe (`!.env.example` in `.gitignore`); to reach the F11 PostgreSQL integration test set `POSTGRES_PASSWORD=cadstudio`. Docs shell blocks must carry `<!-- run -->`, `<!-- run: freecad -->` or `<!-- no-run: reason -->` (a test enforces it). A second run of an example needs a new workspace (documents are never overwritten; the default makes one).
