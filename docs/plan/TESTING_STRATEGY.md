# Testing strategy

Deliverable J of the v2 blueprint. It keeps what works (markers, independent geometry checks, security suite, evidence in the ledger) and adds the environments and rules v2 needs.

## 1. What exists

| Level | Location | Count (2026-12-17) | Runs where |
|---|---|---:|---|
| Unit | `tests/unit` | 559 test functions | Everywhere, CI |
| Adapter (mock and real CAD) | `tests/adapters` | 123 | Mock everywhere; FreeCAD where installed |
| Agent | `tests/agent` | 78 (+ golden YAML) | Fake provider everywhere; `ollama` live on demand |
| API | `tests/api` | 215 | Everywhere (MockAdapter); FreeCAD-marked flows locally |
| Bridge | `tests/bridge` | 76 | Everywhere (real loopback sockets) |
| Desktop | `tests/desktop` | 37 | Offscreen Qt (needs Qt system libraries) |
| End to end | `tests/e2e` | 9 (examples, clean install, old FreeCAD) | Docker for clean install; FreeCAD for examples |
| Security | `tests/security` | 66 functions, 374 cases | Everywhere, CI |
| Web unit | Vitest | 89 | Node |
| Web E2E | Playwright | 54 test definitions (99 runs recorded at F27), axe, screenshot baselines | Chromium on Linux |

Markers (`pyproject.toml`): `unit`, `freecad`, `integration`, `ollama`, `onshape`, `slow`. CI (`.github/workflows/security.yml`): ruff, format check, `not freecad and not integration and not ollama and not onshape`, the security suite, `pip-audit`, `npm audit`, the Docker clean-install test. **Not in CI**: FreeCAD, PostgreSQL, Ollama, Onshape, Vitest, Playwright, desktop screenshot tests, Windows (README, L-15).

## 2. Principles

1. **A real CAD test is the only acceptance evidence for CAD behaviour.** MockAdapter results carry `simulated: true` and prove logic only.
2. **Re-inspect in a fresh process.** A FreeCAD test reopens the saved file in a new FreeCAD process and measures it; it never trusts the process that wrote the file.
3. **Measure against an independent oracle.** Expected values come from the spec (hand-computed geometry, analytic volumes, known dimensions), never from the system under test.
4. **Tolerances, never equality** (C3: 0.01 mm, 0.01°, 1e-4 relative volume).
5. **Evidence labels in PROGRESS.** Every ledger row says which of these ran: `mock`, `real FreeCAD Linux`, `real FreeCAD Windows`, `synthetic server`, `live service`, `real model`.
6. **Failing first for defects.** A bug fix starts with a test shown red against the unfixed code (F30 practice).

## 3. Telling mocked tests from real CAD tests

| Kind | Marker | Adapter | What it proves | Counts as acceptance |
|---|---|---|---|---|
| Unit | none / `unit` | none | Pure logic | No |
| Mock adapter | none | `MockAdapter` (`simulated: true`) | Orchestration, envelopes, error paths | No |
| Stub web adapter | none | Block-mesh stub in Playwright | UI behaviour against the real API | No |
| Real CAD | `freecad` | `FreeCADAdapter` | Geometry, files, CAD behaviour | **Yes** |
| Synthetic server | `onshape` fixtures | `OnshapeAdapter` + fake server | Adapter logic only | No |
| Live service | `onshape`, `ollama`, `cloudllm` (new), `integration` | Real external service | Integration with that service | Yes, for that integration |

Rule for test names: real CAD tests live in files ending `_freecad.py`; synthetic ones say `fake` or `synthetic` in the module name.

## 4. Test levels for v2

### 4.1 Unit
Pure functions in `engineering/`, `cad_ir/`, `agent_core/` (no FreeCAD, no network). New in v2: drawing arrangements and proposals (F33), expression parser fuzzing (F45), provenance verifier (F39), lease logic with simulated clocks (F55), citation validator (F35).

### 4.2 Integration
- **CAD integration**: every operation has a real FreeCAD test with fresh-process re-inspection (CAD_ENGINE_ARCHITECTURE.md §3.3). Reference parts (F38) and reference assemblies (F43) are shared fixtures.
- **Database**: migrations up and down on SQLite (default) and PostgreSQL 16 (`integration`).
- **LLM**: recorded HTTP fixtures for providers; live `ollama` and `cloudllm` runs produce evaluation reports, not pass/fail gates, except the invented-value rate (must be 0).

### 4.3 API
Envelope on every route, authentication on every route, role matrix, cross-organisation denial with real ids, idempotency, pagination, OpenAPI snapshot; one `freecad` flow per CAD-running route.

### 4.4 Frontend
Vitest for state and models; Playwright against the real API with the stub adapter for behaviour, axe light and dark, screenshot baselines at 1280 and 390 px. v2 adds Firefox and Edge (Windows) projects and a FreeCAD-backed browser run per milestone.

### 4.5 End to end
Per milestone, one scripted demo on real FreeCAD on Windows through the web app (and the desktop app from F51), recorded in PROGRESS like the M5 demo script.

### 4.6 Regression
Full default suite at every feature close; collected test ids compared with the previous `Fxx-done` tag (no test may disappear silently); screenshot baselines changed only on purpose and named in the commit.

### 4.7 Performance
`examples/bench.py` extended into a benchmark suite with budgets recorded in PROGRESS:

| Measure | Budget (initial) | Feature |
|---|---|---|
| Flagship plate end to end (after approval) | Linux ≤ 10 s; Windows deferred and unverified (CH-1 measurement not run), then budget set | F37 |
| F33 flagship drawing build | Linux ≤ 30 s; Windows ≤ 60 s | F33, F37 |
| FreeCAD process start | Recorded per OS | CH-1L (Linux); Windows deferred |
| Job throughput (batch of 20 plates) | Recorded; regression above 20 % flagged | F37, F55 |
| API p95 for read routes (SQLite, 10k revisions) | ≤ 200 ms | F55 |

### 4.8 Security
The existing suite (injection fixtures, path fuzzing, upload abuse, process environment and limits, redaction, cross-project access, malformed operations) runs in CI. v2 adds: tests for every new route's roles; IDOR tests on comments and invitations (F54); preview SVG CSP and escaping (F33); "no `eval`/`exec`" scans of `cad_runtime/` and the Live add-on (F37, F52); the injection suite against real models (F36, L-06); an optional OWASP ZAP baseline scan against the Compose stack in CI (F56). Dependency audits stay on every dependency change.

### 4.9 Cross-platform

| Platform | Unit + API | FreeCAD | Web | Desktop | When |
|---|---|---|---|---|---|
| Linux (Ubuntu, Python 3.14) | CI | CI job with FreeCAD 1.1 AppImage (new) | CI Chromium (new: Vitest + Playwright job) | CI offscreen | every push |
| Windows 11 (Python 3.13/3.14) | CI `windows-latest` job (new) | Local Windows machine (deferred, unverified); CI with portable FreeCAD if it proves reliable | Edge locally | Local, then CI build (F51) | every push (unit); every feature (FreeCAD) |
| macOS | Not targeted | — | Safari not targeted | — | — |
| PostgreSQL 16 | CI service job (F55) | — | — | — | every push from F55 |

## 5. Test environments

| Environment | Database | CAD | Model | Purpose |
|---|---|---|---|---|
| Developer Linux | SQLite | FreeCAD 1.1.4 Snap | Fake; Ollama optional | Daily work |
| Developer Windows (deferred, unverified) | SQLite | FreeCAD 1.1.x | Fake; Ollama optional | Target platform evidence, not yet collected |
| CI | SQLite, PostgreSQL service | AppImage FreeCAD in a separate job | Fake only | Every push |
| Evaluation | SQLite | none or FreeCAD | Ollama models and cloud models with keys | Model reports (manual or nightly with secrets) |
| Staging (team server) | PostgreSQL | Image FreeCAD | Configured | Before upgrades |

## 6. Flaky tests

Six timing flakes are recorded (five in PROGRESS, one found in this audit). Policy from now on:

1. A test that fails and then passes on rerun is **flaky**, never "passed".
2. It gets a `flaky` row in Open issues with the failure output, and a quarantine marker `@pytest.mark.flaky_quarantine` that excludes it from the default gate **only** while a fix is scheduled within the next two features.
3. A stability chore before F33 fixes the known family: tests that wait on a job or request reaching a state while a worker thread runs (`settle`, event polling) get explicit synchronisation (event waits with timeouts) instead of polling races.

## 7. Domain-specific oracles

| Domain | Oracle |
|---|---|
| Parts | Bounding box, volume (analytic where possible), solid count, hole positions and diameters re-measured |
| Drawings | Three-way dimension checks; arrangement by projection method; vector-only PDF (no image XObjects); title block fields read back from the reopened page |
| Assemblies | Joint faces measured independently of the solver (F32); interference volumes; DoF summary |
| Conversions | Round trip (bounding box, volume, solids) on re-read files |
| Agent | Golden sets with exact expected fields; invented-value rate 0 |
| Reconstruction | Symmetric-difference volume, face classes, feature counts vs the original IR |
