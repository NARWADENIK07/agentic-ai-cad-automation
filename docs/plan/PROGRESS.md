# PROGRESS — single source of truth

Updated only by `/checkpoint` and `/finish-feature`. If this file and a conversation disagree, this file wins.

## Current focus

- Feature: **F33 IN_PROGRESS** (CAD-to-Drawing workspace, branch `feature/F33-drawing-workspace`). Sub-steps 2a to 2g committed (2g renderers and sheet checks, commit `2d9330a`). Hatch, cutting plane and detail circle are deferred to Step 3. See Work in progress. Precondition: chore CH-1L (Linux baseline with FreeCAD 1.1.x, BLUEPRINT §8.3) is recorded under Environment facts (2026-12-22). Windows is deferred, not blocked (Open issues).
- F32 closed on 2026-12-16. F31 closed on 2026-12-16 (Milestone M7 reached with caveats; tag `v0.1.0-beta.1`). F30 closed on 2026-12-16. F29 SKIPPED on 2026-12-16 (no SOLIDWORKS access, see Ledger). F28 closed on 2026-12-16.
- Next up: F33 (precondition CH-1L met on 2026-12-22; v2 roadmap F33–F56 proposed, ADR D-045, awaiting approval of BLUEPRINT §4). F29 is SKIPPED. Open work is in Open issues: CI coverage, a Windows session, a live Onshape account, a real-model run.
- **Gate before F27: cleared 2026-12-15** by the timing chore on branch `chore/flaky-api-timing` (see the row at the end of Open issues for the cause and the evidence). F27 may start.
- Previous: F27 closed on 2026-12-15 (Milestone M5 reached); F26 closed on 2026-12-15; F25 closed on 2026-12-15; F24 closed on 2026-12-15; F23 closed on 2026-12-15; F22 closed on 2026-12-15; F21 closed on 2026-12-15; F20 closed the same day (Milestone M4 reached)

## Ledger

Status values: `NOT_STARTED` · `IN_PROGRESS` · `DONE` · `BLOCKED` · `SKIPPED`. A dependency is satisfied when it is DONE or SKIPPED.

| ID | Feature | Phase | Depends on | Spec | Status | Done on | Commit | Tests |
|---|---|---|---|---|---|---|---|---|
| F00 | [Repository baseline and audit](features/F00_baseline-audit.md) | 1 CAD core | — | detailed | DONE | 2026-12-14 | see tag `F00-done` | 111 passed with FreeCAD (96 unit + 15 freecad); 96 passed with FreeCAD hidden; ruff clean; doctor tested |
| F01 | [Core contracts: results, errors, units, IDs, logging](features/F01_core-contracts.md) | 1 CAD core | F00 | detailed | DONE | 2026-12-14 | see tag `F01-done` | 211 passed with FreeCAD (196 non-FreeCAD + 15 freecad); ruff clean; 100 new `tests/unit/test_common_*` tests |
| F02 | [Executor hardening, primitives and geometry validation](features/F02_executor-primitives.md) | 1 CAD core | F01 | detailed | DONE | 2026-12-14 | see tag `F02-done` | 259 passed with FreeCAD (236 non-FreeCAD + 23 freecad); 236 passed with FreeCAD hidden; ruff clean; smoke test passes |
| F03 | [Sketches, pad, pocket and feature inspection](features/F03_sketch-pad-pocket.md) | 1 CAD core | F02 | detailed | DONE | 2026-12-14 | see tag `F03-done` | 300 passed with FreeCAD (265 non-FreeCAD + 35 freecad); 265 passed with FreeCAD hidden; ruff clean; smoke test passes; 29 schema unit + 12 FreeCAD new |
| F04 | [Holes, fillets, chamfers and parameter modification](features/F04_holes-fillets-modify.md) | 1 CAD core | F03 | detailed | DONE | 2026-12-14 | see tag `F04-done` | 340 passed with FreeCAD (290 non-FreeCAD + 50 freecad); 290 passed with FreeCAD hidden; ruff clean; smoke test passes; 25 schema unit + 15 FreeCAD new |
| F05 | [Staging, snapshots and revisions](features/F05_revisions-staging.md) | 1 CAD core | F02 | detailed | DONE | 2026-12-14 | see tag `F05-done` | 367 passed with FreeCAD (316 non-FreeCAD + 51 freecad); 316 passed with FreeCAD hidden; ruff clean; smoke test passes; 26 unit + 1 FreeCAD new |
| F06 | [CAD-IR v0.1 and translator](features/F06_cad-ir.md) | 1 CAD core | F04 | detailed | DONE | 2026-12-14 | see tag `F06-done` | 399 passed with FreeCAD (347 non-FreeCAD + 52 freecad); 347 passed with FreeCAD hidden; ruff clean; smoke test passes; 31 unit + 1 FreeCAD new |
| F07 | [Adapter layer, FreeCAD adapter, mock adapter, capabilities](features/F07_adapter-layer.md) | 1 CAD core | F05, F06 | detailed | DONE | 2026-12-14 | see tag `F07-done` | 447 passed, 4 skipped with FreeCAD (380 passed + 3 skipped non-FreeCAD; 67 passed + 1 skipped FreeCAD); ruff clean; smoke test passes; 48 new (23 unit, 13+13 conformance, 3 probe) |
| F08 | [LLM gateway with Ollama and a fake provider](features/F08_llm-gateway.md) | 2 Agent | F01 | detailed | DONE | 2026-12-14 | see tag `F08-done` | 478 passed, 3 skipped with FreeCAD and live Ollama (410 passed + 2 skipped non-FreeCAD; 67 passed + 1 skipped FreeCAD; 1 ollama); ruff clean; 30 new (29 unit, 1 ollama) |
| F09 | [Agent graph part 1: intent, requirements, clarification](features/F09_agent-requirements.md) | 2 Agent | F06, F08 | detailed | DONE | 2026-12-15 | see tag `F09-done` | 529 passed, 2 skipped with FreeCAD (462 passed + 1 skipped non-FreeCAD; 67 passed + 1 skipped FreeCAD); ruff clean; 52 new (23 golden, 9 flow, 20 unit) + 1 ollama test; Ollama golden pass rate not measured |
| F10 | [Agent graph part 2: plan, approve, execute, validate, report (Milestone M1)](features/F10_agent-execution.md) **(M1)** | 2 Agent | F05, F07, F09 | detailed | DONE | 2026-12-15 | see tag `F10-done` | 582 passed, 2 skipped with FreeCAD (512 passed + 1 skipped non-FreeCAD; 70 passed + 1 skipped FreeCAD); ruff clean; 53 new (25 planning/policy/recovery/measure unit, 18 execution with MockAdapter, 6 CLI, 2 FreeCAD flagship + box, 1 FreeCAD STEP export, 1 STEP capability unit); no Ollama run; flagship passes on MockAdapter and FreeCAD (M1) |
| F11 | [Persistence, repositories and audit log](features/F11_persistence.md) | 3 Platform | F10 | detailed | DONE | 2026-12-15 | see tag `F11-done` | 600 passed, 2 skipped with FreeCAD (529 passed + 1 skipped non-FreeCAD, ollama excluded; 71 passed + 1 skipped FreeCAD); ruff clean; 18 new (17 unit, 1 PostgreSQL integration, passed against postgres:16) + 1 FreeCAD DB flagship; agent suite also passes on the DB sinks (56) |
| F12 | [Backend API v1](features/F12_api-v1.md) | 3 Platform | F11 | detailed | DONE | 2026-12-15 | see tag `F12-done` | 643 passed, 2 skipped with FreeCAD (572 passed + 1 skipped non-FreeCAD, ollama and integration excluded; 71 passed + 1 skipped FreeCAD); ruff clean; 43 new in `tests/api` (flow with MockAdapter, envelope over 26 routes, idempotency, traversal, oversized upload); legacy 24 pass; PostgreSQL not run |
| F13 | [Background jobs and live events](features/F13_jobs-events.md) | 3 Platform | F12 | detailed | DONE | 2026-12-15 | see tag `F13-done` | 663 passed, 2 skipped with FreeCAD (591 passed + 1 skipped non-FreeCAD, ollama and integration excluded; 72 passed + 1 skipped FreeCAD); ruff clean; 19 new (14 jobs API, 4 cancellation unit, 1 FreeCAD job flow) and 5 F12 tests updated for 202; migration 0003 on SQLite only; Ollama and PostgreSQL not run |
| F14 | [Authentication and authorization (Milestone M2)](features/F14_auth.md) **(M2)** | 3 Platform | F13 | detailed | DONE | 2026-12-15 | see tag `F14-done` | 691 passed, 2 skipped with FreeCAD (619 passed + 1 skipped non-FreeCAD, ollama and integration excluded; 72 passed + 1 skipped FreeCAD); ruff clean; 30 new (24 `tests/api/test_auth.py`, 6 `test_auth_core.py`); 1 F12 test and the legacy `tests/test_api.py` setup changed; migration 0004 on SQLite only; PostgreSQL not run |
| F15 | [Web app shell and Claude-style design system](features/F15_web-shell.md) | 4 Interface | F14 | detailed | DONE | 2026-12-15 | see tag `F15-done` | Vitest 24 passed; Playwright 15 passed (axe light and dark, 6 screenshot baselines); `tsc` strict clean; ruff clean; Python unchanged: 619 passed + 1 skipped, 72 passed + 1 skipped FreeCAD; verified live against the real API; Windows and a 1024 px screenshot not covered |
| F16 | [Chat workspace: clarification, plan approval, tool steps](features/F16_chat-workspace.md) | 4 Interface | F15, F13 | detailed | DONE | 2026-12-15 | see tag `F16-done` | Vitest 35 passed; Playwright 38 passed (flagship on the real API with MockAdapter, assumed-parameter gate, reconnect, keyboard-only, Stop, axe light and dark, 15 new baselines); `tsc` strict clean; ruff clean; Python 620 passed + 1 skipped, FreeCAD API test passed; Windows, live Ollama and a FreeCAD-backed UI run not covered |
| F17 | [Artifact panel and 3D viewer](features/F17_artifact-viewer.md) | 4 Interface | F16 | detailed | DONE | 2026-12-15 | see tag `F17-done` | Vitest 45 passed; Playwright 57 passed (viewer draws and responds, tabs by keyboard, STEP download, flagship on the real API, integrity error, axe light and dark, 10 new panel baselines); Python 626 passed + 1 skipped, FreeCAD 74 passed + 1 skipped (flagship preview bounds match 120 x 80 x 10 mm within 0.01 mm; size guard); `tsc` strict clean; ruff clean; Windows, a FreeCAD-backed browser run and non-Chromium browsers not covered |
| F18 | [Project, document, revision, job and settings screens (Milestone M3)](features/F18_project-screens.md) **(M3)** | 4 Interface | F17 | detailed | DONE | 2026-12-15 | see tag `F18-done` | Vitest 54 passed; Playwright 83 passed (7 behaviour flows on the real API incl. viewer role, 19 screen axe and baseline checks, 1024 and 390 px layouts; 10 + 17 new baselines); Python 642 passed + 1 skipped (16 new, `test_project_screens_api.py`), FreeCAD 74 passed + 1 skipped; `tsc` strict clean; ruff clean; openapi current; Windows, non-Chromium browsers, PostgreSQL and a FreeCAD-backed browser run not covered |
| F19 | [Local CAD bridge](features/F19_local-bridge.md) | 4 Interface | F14, F13 | detailed | DONE | 2026-12-15 | see tag `F19-done` | Python 744 passed + 1 skipped (101 new in `tests/bridge`, real loopback server and client, hostile-bridge and port tests), FreeCAD 75 passed + 1 skipped (1 new: flagship through the bridge with real FreeCAD, STEP hash equal on both sides); Vitest 54 passed; Playwright 83 passed; `tsc` clean; ruff clean; openapi and `api-schema.ts` regenerated; migration 0005 on SQLite only; Windows and PostgreSQL not run |
| F20 | [Desktop shell (Milestone M4)](features/F20_desktop-shell.md) **(M4)** | 4 Interface | F19, F18 | detailed | DONE | 2026-12-15 | see tag `F20-done` | Python 796 passed + 1 skipped (52 new in `tests/desktop`), FreeCAD 76 passed + 1 skipped (1 new: flagship in the desktop shell on real FreeCAD); Vitest 59 passed (5 new); Playwright 87 passed (4 new parity references); parity 0.3 to 0.6 % pixels differ (limit 3 %); `tsc` strict clean; ruff clean; openapi current; Windows, non-offscreen display, WebGL viewer in the shell and PostgreSQL not run |
| F21 | [Parameter change and impact analysis](features/F21_change-impact.md) | 5 Engineering intelligence | F04, F11, F13 | detailed | DONE | 2026-12-15 | see tag `F21-done` | Python 961 passed + 2 skipped (not integration, not ollama; includes 84 FreeCAD, 8 new: dry run 4, API apply 4), 3 deselected; the run had 1 flaky failure that passed 5/5 alone (logged); PostgreSQL 16 migration 0006 integration passed; Vitest 71 passed (12 new); Playwright 91 passed (4 new, 6 of 6 full runs green); `tsc` strict clean; ruff clean; openapi current; Ollama, Windows and bridge changes not run |
| F22 | [STEP/IGES import and export, honest conversion](features/F22_step-conversion.md) | 5 Engineering intelligence | F07 | detailed | DONE | 2026-12-15 | see tag `F22-done` | Python 1040 passed + 2 skipped (not integration, not ollama; includes FreeCAD: 12 export/import, 11 recognition, 7 API); new unit 27, API 15 + 7; Vitest 79 passed (8 new); Playwright 95 passed (4 new; 3 document-page baselines regenerated on purpose); `tsc` strict clean; ruff clean; openapi and capability matrix current; PostgreSQL, Ollama, Windows and bridge not run |
| F23 | [Assembly intelligence](features/F23_assemblies.md) | 5 Engineering intelligence | F07, F10 | detailed | DONE | 2026-12-15 | see tag `F23-done` | Python 1096 passed + 2 skipped (not integration, not ollama; 965 + 1 skipped without FreeCAD, 131 + 1 skipped with `freecad`); new: 41 unit in `tests/unit/test_assembly.py`, 15 real-FreeCAD in `tests/adapters/test_assembly_freecad.py`; ruff clean; openapi and capability matrix current; no web change; PostgreSQL, Ollama, Windows, bridge and a FreeCAD without the Assembly workbench not run |
| F24 | [CAD-to-drawing](features/F24_cad-to-drawing.md) | 5 Engineering intelligence | F07 | detailed | DONE | 2026-12-15 | see tag `F24-done` | Python 1137 passed + 2 skipped (not integration, not ollama; 997 + 1 skipped without FreeCAD, 140 + 1 skipped with `freecad`); new: 21 unit in `tests/unit/test_drawing_engine.py`, 11 in `tests/unit/test_drawing_adapters.py`, 9 real-FreeCAD in `tests/adapters/test_drawing_freecad.py`; ruff clean; capability matrix and openapi current; no web change; PostgreSQL, Ollama, Windows, bridge and a FreeCAD without TechDraw not run |
| F25 | [Drawing-to-CAD with confirmation](features/F25_drawing-to-cad.md) | 5 Engineering intelligence | F24, F10 | detailed | DONE | 2026-12-15 | see tag `F25-done` | Python 1104 passed + 1 skipped (not freecad, not integration, not ollama; 1073 passed + 18 skipped with the six optional packages hidden), FreeCAD 140 passed + 1 skipped; new: 103 across `tests/unit/test_drawing_*` (29 grammar, 17 roles, 20 service, 4 OCR, 5 accuracy, 6 gate), `tests/agent/test_drawing_flow.py` 10, `tests/api/test_drawings_api.py` 12, +3 in `test_cli.py`; ruff clean; openapi and `api-schema.ts` current; **accuracy baseline (1 synthetic drawing, 15 values): PDF text 15 clean / 0 silent wrong; OCR 200 dpi 7 clean + 4 recoverable + 2 conflicts + 4 missing / 0 silent wrong; scan needs the sheet unit then 7 + 4 + 2 + 4 / 0 silent wrong** (`docs/plan/reports/F25_accuracy.md`); web card, Windows, a real vision model, PostgreSQL, Ollama and bridge not run |
| F26 | [Engineering knowledge (RAG) and rule packs](features/F26_knowledge-rag.md) | 5 Engineering intelligence | F11, F10 | detailed | DONE | 2026-12-15 | see tag `F26-done` | Python 1342 passed + 5 skipped in one full run (`not integration and not ollama`, includes FreeCAD); 1202 passed + 4 skipped unmarked (`not freecad and not integration and not ollama`); 1169 passed + 23 skipped with chromadb, docx, pypdf, numpy, cv2, onnxruntime, rapidocr and PIL hidden; PostgreSQL integration 1 passed (migration 0007 on postgres:16); `ollama` live gold set 1 passed; new: 102 across `tests/unit/test_knowledge_engine.py` 32 (2 skip without docx or chromadb), `test_rule_packs.py` 28, `test_knowledge_gold.py` 6, `test_knowledge_ollama_live.py` 1, `tests/api/test_knowledge_service.py` 13, `test_knowledge_api.py` 7, `test_knowledge_agent_api.py` 6, `tests/agent/test_knowledge_flow.py` 9; ruff clean; `tsc --noEmit` clean; openapi and `api-schema.ts` current; **gold set (12 passages, 10 answerable questions): hashing top 1 5/10, top 3 8/10; nomic-embed-text top 1 8/10, top 3 8/10; paraphrase 1/3 for both** (`docs/plan/reports/F26_retrieval.md`); one flaky failure in the first full run (see Open issues); web UI, Windows, BGE-M3 not run |
| F27 | [Automation studio and background batches (Milestone M5)](features/F27_automation-studio.md) **(M5)** | 5 Engineering intelligence | F13, F10 | detailed | DONE | 2026-12-15 | see tag `F27-done` | Python 1460 passed + 5 skipped in one full run (`not integration and not ollama`, includes FreeCAD); PostgreSQL integration 1 passed (migration 0008 on postgres:16); `tests/api` 5 full runs without a flake (232 passed in each of the last two); Vitest 89 passed; Playwright 99 passed (axe light and dark); `tsc --noEmit` clean; ruff clean; new: 68 unit (`test_workflows` 42, `test_macro_export` 15, `test_batches` 11), 45 API (`test_workflows_api` 16, `test_workflow_runs` 15, `test_batches_api` 14), 3 FreeCAD (`test_workflows_freecad`, `test_batches_freecad` 2), Vitest 10, Playwright 4 |
| F28 | [Onshape adapter](features/F28_onshape-adapter.md) | 6 Multi-CAD | F07, F10 | detailed | DONE | 2026-12-16 | see tag `F28-done` | Python 1502 passed + 5 skipped in one full run (`not integration and not ollama and not onshape`, includes FreeCAD; baseline was 1460, so +42 and nothing lost); new: 13 conformance (`test_conformance_onshape`, no skips) and 29 adapter tests against a **synthetic** server, 5 in `test_edit_guards`; ruff clean; capability matrix current. **Not run: any live Onshape call** (`-m onshape` test written, no account). Operations narrower than the outline: only `add_pad` is native; holes, fillets, chamfers, sphere, cone unsupported (not in the public docs); parity report in fixture mode only |
| F29 | [SOLIDWORKS adapter prototype (Milestone M6)](features/F29_solidworks-adapter.md) **(M6)** | 6 Multi-CAD | F07, F28 | outline | SKIPPED | 2026-12-16 | none | no code written. Reason: the feature file requires a licensed SOLIDWORKS install and says to skip without one; this machine is Linux (no Windows, no Wine, no SOLIDWORKS variables) |
| F30 | [Security review and hardening](features/F30_security-hardening.md) | 7 Release | F27, F20 | detailed | DONE | 2026-12-16 | see tag `F30-done` | Python 1882 passed + 5 skipped in one full run (`not integration and not ollama and not onshape`, includes FreeCAD; baseline 1502, +380, nothing lost); 374 new in `tests/security` (each shown red against the unfixed behavior, or caught by a deliberate break where no bug existed); ruff clean; `pip-audit`: 4 chromadb advisories with no fix, registered (L-01); `npm audit` 0. 9 defects fixed (F30-01..09), no authorization bug found. **Not run:** Windows, PostgreSQL, Ollama, live Onshape, a real model against hostile text, the CI workflow (first ran later the same day; passing since `6c42cbd`), an external penetration test, Vitest and Playwright (no web change) |
| F31 | [Packaging, documentation and beta (Milestone M7)](features/F31_beta-release.md) **(M7)** | 7 Release | F30 | detailed | DONE | 2026-12-16 | see tags `F31-done` and `v0.1.0-beta.1` | Python 1945 passed + 6 skipped in one full run (`not integration and not ollama and not onshape`, includes FreeCAD; baseline 1882 + 5; collected ids vs `F30-done`: 0 removed, 64 added); new: 11 `test_web_static`, 15 `test_freecad_version_gate`, 9 `test_release_files`, 10 `test_release_policy` (1 skips), 8 `test_version`, 9 `tests/e2e/test_examples.py`, 1 flow test; clean install script **PASS 12 of 12** (`docs/release/CLEAN_INSTALL_REPORT.md`, FreeCAD 1.0.0 in the image); ruff check and format clean; `pip-audit` clean (5 registered chromadb rows ignored), `npm audit` 0. **Not run:** Windows, macOS, a clean machine for the desktop package, a real model, live Onshape, Vitest and Playwright (no web change). The CI workflow first ran after the close: `clean-install` and `dependency-audit` passed, `python` failed until the Qt libraries were added (`6c42cbd`) |
| F32 | [Assembly validation that cannot pass an unsolved assembly](features/F32_assembly-validation.md) | 7 Release | F23, F31 | detailed | DONE | 2026-12-16 | see tag `F32-done` | Python 1962 passed + 6 skipped in one full run (`not integration and not ollama and not onshape`, includes FreeCAD 1.1.4; baseline 1945); integration 2 passed (`test_assembly_old_freecad`, `test_clean_install`); 15 of 15 assembly tests in the 1.0.0 image (by hand); 5 mutations caught; ruff check and format clean. **Not run:** Windows, other 1.0.x or 1.1.x builds, PostgreSQL, Ollama, live Onshape, the CI workflow on this branch (not pushed) |
| F33 | [CAD-to-Drawing workspace](features/F33_drawing-workspace.md) | 8 Product surface | F24, F18, F13 | detailed | IN_PROGRESS | | | |
| F34 | [Drawing-to-CAD workspace](features/F34_drawing-intake-workspace.md) | 8 Product surface | F25, F18, F16 | outline | NOT_STARTED | | | |
| F35 | [Engineering knowledge workspace and cited answers](features/F35_knowledge-workspace.md) | 8 Product surface | F26, F16, F18 | outline | NOT_STARTED | | | |
| F36 | [LLM providers, budgets and evaluation harness](features/F36_llm-providers-evaluation.md) | 9 General modeling | F08, F09, F10 | outline | NOT_STARTED | | | |
| F37 | [Runtime v2: modular FreeCAD runtime and batched execution](features/F37_runtime-v2.md) | 9 General modeling | F07, F13 | outline | NOT_STARTED | | | |
| F38 | [Modeling vocabulary v2 and CAD-IR 0.3](features/F38_modeling-vocabulary-v2.md) | 9 General modeling | F37, F06, F04 | outline | NOT_STARTED | | | |
| F39 | [Text-to-CAD v2: model-proposed feature graphs](features/F39_text-to-cad-v2.md) | 9 General modeling | F36, F38 | outline | NOT_STARTED | | | |
| F40 | [Natural-language modification v2](features/F40_nl-modification-v2.md) | 9 General modeling | F39, F21 | outline | NOT_STARTED | | | |
| F41 | [STEP-to-CAD v2: feature reconstruction](features/F41_step-reconstruction.md) | 10 Reverse engineering | F22, F38, F39 | outline | NOT_STARTED | | | |
| F42 | [Drawing-to-CAD v2 and Sketch-to-CAD](features/F42_drawing-sketch-to-cad-v2.md) | 10 Reverse engineering | F34, F39, F36 | outline | NOT_STARTED | | | |
| F43 | [Assembly workspace](features/F43_assembly-workspace.md) | 11 Assemblies and product data | F32, F23, F18 | outline | NOT_STARTED | | | |
| F44 | [Materials and mass properties](features/F44_materials.md) | 11 Assemblies and product data | F07, F18 | outline | NOT_STARTED | | | |
| F45 | [Parameters, equations and tolerances](features/F45_parameters-equations.md) | 11 Assemblies and product data | F38, F40 | outline | NOT_STARTED | | | |
| F46 | [Bill of materials and exploded views](features/F46_bom-exploded-views.md) | 11 Assemblies and product data | F43, F44 | outline | NOT_STARTED | | | |
| F47 | [Assembly modification and assembly drawings](features/F47_assembly-change-drawings.md) | 11 Assemblies and product data | F43, F46, F33, F45 | outline | NOT_STARTED | | | |
| F48 | [Revision comparison v2](features/F48_revision-comparison-v2.md) | 12 Change and automation | F39, F33, F17 | outline | NOT_STARTED | | | |
| F49 | [Engineering change management v2](features/F49_change-management-v2.md) | 12 Change and automation | F48, F43, F33, F21 | outline | NOT_STARTED | | | |
| F50 | [AI-authored automations](features/F50_ai-automations.md) | 12 Change and automation | F27, F39 | outline | NOT_STARTED | | | |
| F51 | [Desktop app v2: Windows installer and bundled local server](features/F51_desktop-v2.md) | 13 Live agent and desktop | F20, F31 | outline | NOT_STARTED | | | |
| F52 | [Live CAD Agent for FreeCAD](features/F52_live-cad-agent.md) | 13 Live agent and desktop | F51, F19, F39, F40 | outline | NOT_STARTED | | | |
| F53 | [Multi-CAD verification: live Onshape](features/F53_multicad-verification.md) | 13 Live agent and desktop | F28 | outline | NOT_STARTED | | | |
| F54 | [Team collaboration](features/F54_team-collaboration.md) | 14 Team and production | F14, F18 | outline | NOT_STARTED | | | |
| F55 | [Production platform: durable workers, storage and shared limits](features/F55_production-platform.md) | 14 Team and production | F13, F11 | outline | NOT_STARTED | | | |
| F56 | [Observability, operations and hardening v2](features/F56_observability-hardening-v2.md) | 14 Team and production | F55, F30 | outline | NOT_STARTED | | | |

## Work in progress

Written by `/checkpoint`, cleared by `/finish-feature`.

### F33 (IN_PROGRESS, started 2026-12-22)

- **Branch:** `feature/F33-drawing-workspace`. **Last code commit:** `ea34869` (Step 3 item 6, naming guard). **Checkpoint commit:** the `wip(F33)` commit that follows it.
- **Phase:** Step 2 (drawing model v2, pure code in `engineering/drawing_engine/`) is complete except the Step 2g items deferred below. Step 3 (runtime and adapter) has not started.

**Done (files, operations, tests), in commit order:**
- `f5bd6bf` amendment: `left` view direction (`models.py`); runtime C13 literal kept at F24 values. Tests: `test_drawing_model_v2.py`, `test_drawing_standards.py`, `test_drawing_layout.py`.
- `35e605b` ADR D-046; CONTRACTS 1.16.
- `b97285b` 2a: v2 fields on `ViewModel`/`DrawingModel`; `spec.py` (`DrawingSpec` v1, `spec_hash`). Tests: `test_drawing_model_v2.py`, `test_drawing_spec.py`.
- `dfb1535` 2b: `standards.py` (arrangement, `projection_allowed`, `hole_callout`, `projection_label`). Tests: `test_drawing_standards.py`.
- `a692b32` 2c: `layout.py` (`place_views`, `check_layout`, `LayoutError`). Tests: `test_drawing_layout.py`.
- `816c0f6` 2d: `proposals.py` (`propose_views`, `is_through`). Tests: `test_drawing_proposals.py`.
- `3cfad43` 2e: `titleblock.py` (`build_title_block`, `validate_notes`). Tests: `test_drawing_titleblock.py`.
- `aacf485` 2f: `plan.py` (`plan_feature_dimensions`, grouped holes, depth planned only). Tests: `test_drawing_feature_plan.py`.
- `628268d` fix: detail ratio absolute to the real part (ISO 5455).
- `2d9330a` 2g: renderers and sheet checks.
  - `primitives.py`: `Line.dash`; `is_v2(model)` (true when `title_block` is non-empty); v2 branch draws the generated 4x5 title block (`_title_block_v2`, `FIELD_LABELS`), the projection text label (`Projection: <label>`), dashed hidden edges (`view_<id>_hidden`, `HIDDEN_DASH_MM`), center lines through dimensioned holes (`center_<dim id>`, `CENTER_DASH_MM`), and the numbered notes block (`_notes`). F24 data takes the unchanged F24 title block path.
  - `svg.py`, `pdf.py`: honour `Line.dash` (SVG `stroke-dasharray`; PDF `[..] 0 d` in points, reset after each dashed line).
  - `verify.py`: `sheet_checks(model)` returns `projection_arrangement`, `projection_symbol_present`, `views_inside_sheet`, `views_no_overlap`, `titleblock_fields` (`SHEET_CHECK_IDS`). `vector_checks(pdf)` returns `pdf_vector_only`.
  - Tests: `tests/unit/test_drawing_render_v2.py` (7), `tests/unit/test_drawing_sheet_checks.py` (12).
- `ea34869` Step 3 item 6: naming guard (D-S7). `models.VIEW_ID_PATTERN` = `^[a-z][a-z0-9_]{0,31}$`; `AddViewParams.view_id` refuses other ids with reason `bad_object_name` in `details.problems`, before any process (`validate_params`; `execute` tested with a launcher that fails if called). Mock adapter inherits it. Tests: `tests/unit/test_drawing_names.py` (16).

**Tests at `ea34869` (run before the commit, on the committed code):**
- `python -m pytest -q tests/unit/test_drawing_*.py` : **246 passed** (0 failed, 0 skipped).
- `python -m pytest -q -m "not freecad and not integration" tests/unit tests/adapters tests/agent tests/api` : **1334 passed, 6 skipped, 133 deselected** (138.9 s). Baseline before F33 was 1299 passed.
- `python -m pytest -q -m freecad tests/adapters/test_drawing_freecad.py` : **9 passed** (FreeCAD 1.1.4, Linux, 41.6 s).
- `python -m ruff check .` : clean. `python -m ruff format --check .` : 518 files already formatted.
- **Failing tests: none.**

**Not done in Step 2g (deferred, recorded as Open issues F33-HATCH and F33-NOTES-LAYOUT):**
- Section hatch (45 degrees), cutting-plane line with arrows, detail circle with label. The model has no cut-face, cut-line or detail-circle data. These need a C15 addition (ADR) and runtime data, so they belong to Step 3.
- Verify checks `dxf_reread`, `view_<id>_from_brep`, `section_<id>_hatch_area`, `detail_<id>_scale_measured`: Step 3 (they need the runtime or the DXF path).
- Notes-versus-view clearance: not a check. A new C14 id needs an ADR.
- Center marks are drawn only for dimensioned holes, from the diameter dimension's center. They are not checked on real FreeCAD (Step 3 item 8).
- Title block text width is not measured against cell width. Long values may run past the cell.
- Graphic projection symbol: not drawn (F33-SYMBOL). The text label ships.
- `view_<id>` TechDraw naming guard (D-S7): Step 3 item 6. Not in 2g.

**Next steps, in order (start here):**
1. Owner decision (blocks Step 3 start): confirm that the 2g remainder (hatch, cutting plane, detail circle, `view_<id>_from_brep`, `dxf_reread`) moves into Step 3. Recommended yes. Record the answer in DECISIONS (an addendum to D-046).
2. ADR addendum for C15: fields for section cut line, detail circle and hatch polygons on `ViewModel` (all optional, default empty, so F24 and 2g data load unchanged). Needed before Step 3 item 2 draws anything.
3. Step 3 item 1: schemas in `cad_engine/schemas/drawing.py` (`add_section_view`, `add_detail_view`, `add_annotation`, `set_title_block`, `create_drawing.projection`, `add_view.show_hidden`, `export_drawing` DXF). C5 names to update in `tests/adapters/conformance.py`.
4. DONE in `ea34869` (Step 3 item 6). Still open for item 6: the FreeCAD half of test 6a (a saved file with `view_<id>` names reopened in a fresh process and read back) is not written yet.
5. Then Step 3 items 2 to 5, 7 to 9 in the spec order. Each step gets its own commit with tests.

**Failing or skipped tests and suspected cause:** no failing tests. 6 skipped are optional packages (unchanged from before F33). No F33 FreeCAD test exists for hidden edges, center lines or the title block yet (the FreeCAD drawing tests cover F24 only). That is Step 3.

**Decisions made, not yet in DECISIONS.md:** none. Written as D-046 addendum 3 (2g) and addendum 4 (naming guard) in this checkpoint.

**Questions still open for the owner (each blocks a named step):**
1. F33-INSP-1 and F33-INSP-2: may `inspect_document` gain counterbore, countersink, stepped bore and pocket fields? C15 change, needs an ADR. Blocks: counterbore and pocket sections.
2. F33-SYMBOL: confirm the ISO 5456-2 (or IS/SP 46) graphic projection symbol orientation. Blocks: the graphic symbol only.
3. F33-DEPTH-MODEL: approve an ADR amendment so `DimensionModel` can carry kind `depth`. Blocks: depth dimensions on the sheet (Step 3).
4. F33-K2: approve the timing of the ISO first-angle flip (visible output change). Not in 2g.
5. New: confirm the 2g remainder moves to Step 3 (next steps item 1).
6. New: should notes-versus-view clearance become a C14 check id (needs ADR), or should layout reserve space for notes?

**Open issues still open (PROGRESS, Open issues):** F33-INSP-1, F33-INSP-2, F33-DEPTH-MODEL, F33-WIRE, F33-SYMBOL, F33-K2, F33-2D, F33-HATCH, F33-NOTES-LAYOUT.

**Commands to resume:**
- Drawing unit tests (about 6 s): `python -m pytest -q tests/unit/test_drawing_*.py`
- Full non-FreeCAD suite (about 140 s; run with timeout 600000): `python -m pytest -q -m "not freecad and not integration" tests/unit tests/adapters tests/agent tests/api`
- FreeCAD drawing tests (about 42 s): `python -m pytest -q -m freecad tests/adapters/test_drawing_freecad.py`
- Lint and format gate: `python -m ruff check .` and `python -m ruff format --check .`
- FreeCAD binary: `/snap/bin/freecad.cmd`. Spike scripts (git-ignored): `output/spike_f33/`.

## Environment facts

Filled by F00 on 2026-12-14, measured on the development machine used for F00 (Linux). Correct them whenever they change. Windows is not yet verified.

- OS: Linux 7.0.0-48-generic (F00 machine). Windows (CLAUDE.md dev machine): not verified; run `python scripts/doctor.py` there first.
- App Python (venv): `.venv` on Python 3.14.4 (`/usr/bin/python3.14`). FastAPI 0.166.0, Pydantic 2.14.4, SQLAlchemy 2.1.10, Alembic 1.20.1, LangGraph 1.3.3 and PySide6 6.12.1 all resolve on it (dry run). No ADR needed.
- FreeCAD executable: `/snap/bin/freecad.cmd` (Snap, Linux). Earlier note for Windows `C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe` is unverified here.
- FreeCAD version / bundled Python: FreeCAD **1.1.4** (Revision 44227 +813) / bundled Python **3.12.3**
- Git: 2.53.0
- Node.js: v22.24.0 / npm 10.9.9 installed 2026-12-15 from the official tarball (sha256 verified) into `~/.local/node`; add `~/.local/node/bin` to `PATH` to use it (F15).
- Baseline test result: before F00 changes, 95 passed with FreeCAD; 14 failed and 81 passed with FreeCAD hidden. After F00: 111 passed with FreeCAD; 96 passed and 15 skipped with FreeCAD hidden (see `AUDIT.md` §1, §6).
- Unit test command: `python -m pytest -m "not freecad and not integration"` (96 tests). FreeCAD tests: `python -m pytest -m freecad` (15). Lint: `python -m ruff check .`. Health check: `python scripts/doctor.py`.

### CH-1L: Linux baseline with FreeCAD 1.1.x (2026-12-22)

Run on the Linux development machine. Windows was not run and is not claimed.

- FreeCAD: **1.1.4**, found by `scripts/doctor.py` as `/snap/bin/freecad.cmd` (Snap; the binary is `/snap/freecad/current/usr/bin/FreeCADCmd`). `FREECAD_CMD` is not set in the environment. Bundled Python is 3.12.3 (as recorded by F00).
- Doctor: 18 required checks, 0 failures; 2 optional warnings (PostgreSQL and Redis not running, both optional). Ollama reachable.
- App Python: 3.14.4 in `.venv`.
- Unit suite `python -m pytest -m "not freecad and not integration"`: **1814 passed, 6 skipped, 155 deselected**, exit 0 (214.8 s). The 6 skip reasons were not captured.
- FreeCAD suite `python -m pytest -m freecad`: **151 passed, 1 skipped, 1823 deselected**, exit 0 (252.0 s). The skip reason was not captured.
- Failures: none. The line `Release of profile requested but WebEnginePage still not deleted` printed at exit is a Qt teardown message, not a test failure.
- Skipped tests (7 in total, all reasons recorded by `pytest -rs`):
  - Unit run: `tests/adapters/conformance.py:247` (capability: mock reports every executable operation supported); `tests/adapters/test_onshape_live.py:24` (needs Onshape credentials in the environment); `tests/unit/test_knowledge_engine.py:91` (`docx` not installed); `tests/unit/test_knowledge_engine.py:410` and `tests/unit/test_knowledge_gold.py:101` (`chromadb` not installed, optional extra, L-01); `tests/unit/test_release_policy.py:141` (empty parameter set: no docs command is marked runnable without FreeCAD, by design).
  - FreeCAD run: `tests/adapters/conformance.py:247` (capability: freecad reports every executable operation supported; the unsupported-operation conformance check only runs when some operation is unsupported).
- F24 flagship drawing test `tests/adapters/test_drawing_freecad.py::test_flagship_plate_drawing_dimensions_match_the_model` on FreeCAD 1.1.4, Linux: **PASSED**, 4.75 s call (6.05 s with setup). F33 builds on this path.
- Not run in CH-1L (CH-1 steps 5 and 7): FreeCAD process-start timing, the F24 flagship duration, `npm ci` / `npm run build` and the browser run.

## Contract changes log

| Date | Contract | Change | ADR | Features affected |
|---|---|---|---|---|
| 2026-12-16 | C14 | Additive assembly check `joint_faces_<joint_id>`, measured from the selected faces. Contracts version 1.15. No shape broken; an assembly that passed before can now fail. | D-044 | — |
| 2026-12-15 | C21 (new), C4, C10, C11, C12 | Workflows and batches: schema, parameter substitution, batch and item statuses, routes and actions, prefixes `wf_` `bat_`, batch confirmation by a reviewer. Contracts version 1.14. No existing shape broken. | D-038 | F28+ |
| 2026-12-15 | C20 (new), C11, C14, C2, C9 | Knowledge and rule packs: document, chunk, citation, hit and search answer shapes; rule pack format with a closed six-check vocabulary; routes and actions `KNOWLEDGE_READ`, `KNOWLEDGE_WRITE`; rule check keys and ids in C14 (`rule_<pack>_<rule>[_<k>]`, source `rule_packs`); C2 reasons and `knowledge_packages_missing`; additive `hints` and `hints_note` on a clarification question. Contracts version 1.13. No existing shape broken. | D-037 | F27 |
| 2026-12-15 | C19 (new), C6, C9, C10, C11 | Drawing intake: interpretation and decision shapes, confirmation gate (`extracted` + unconfirmed never reaches a plan), `Requirement.confirmed`, pause in `confirm_drawing`, progress phase `drawing_confirmation_required`, drawing routes and `drawing_id`, `Message.images`. Contracts version 1.12. No shape broken (`confirmed` defaults to false; the older attachment path now needs confirmation). | D-036 | F25 |
| 2026-12-15 | C5, C8, C12, C13, C14, C15 | Four drawing operations; `features.drawing` and operation rows; drawing risk note; runtime ops `create_drawing`, `add_view`, `add_dimension`, read-only `export_drawing` (app writes and re-reads the file); drawing check ids; drawing data in results. Contracts version 1.11. No shape broken. | D-035 | F24 |
| 2026-12-15 | C5, C6, C8, C12, C13, C14, C15 | Six assembly operations; CAD-IR 0.2 as a separate `AssemblyIR` (0.1 unchanged); `features.assembly_joints`; assembly risk rule; assembly check ids; assembly inspection model with DoF `method: computed`. Contracts version 1.10. No shape broken. | D-034 | F23 |
| 2026-12-15 | C7, C8, C11, C13, C15 | `GeometryImporter`; STEP/IGES/STL formats and `feature_recognition`; import `format` and export download routes; runtime ops `export_geometry`, `import_geometry`; `provenance` and `recognized` in inspections. Contracts version 1.9. No shape broken. | D-033 | F22 |
| 2026-12-15 | C18 (new), C7 | Impact report, change-request status machine, `/changes` routes, `change_request_id` on revisions, agent change plan; optional `DocumentImporter` note on C7. Contracts version 1.8. No shape broken. | D-032 | F21 |
| 2026-12-15 | C17 (new) | Desktop channel allowlist: `openFileDialog`, `revealInFolder`, `bridgeStatus`, origin and argument rules, `desktop:file-chosen` event, gateway behavior. Contracts version 1.7. No shape broken. | D-031 | F20 |
| 2026-12-15 | C16 (new), C11, C2 | Bridge protocol (frames, commands, grants, pairing, file transfer), bridge routes, `bridge` adapter id; C2 usage notes. Contracts version 1.6. No shape broken. | D-030 | F19 |
| 2026-12-15 | C11 | Project-screen routes and actions (diff, rollback, audit, organization, environment diagnostics, `role` in views). Contracts version 1.5. No shape broken. | D-029 | F18 |
| 2026-12-15 | C8, C11, C13 | Preview artifact: `features.preview_mesh`, preview route and artifact fields, runtime op `export_preview`. Contracts version 1.4. No shape broken. | D-028 | F17 |
| 2026-12-15 | C2, C11 | Implementation notes only (401/403/404 semantics, `RATE_LIMITED` on auth, every route authenticated, auth routes). Contracts version 1.3. No shape change. | D-025 | F14 |
| 2026-12-15 | C10 | Implementation notes only (statuses, payloads, stream URL). Contracts version 1.2. No shape change. | D-024 | F13 |
| 2026-12-15 | C11 | Implementation notes only (envelope keys, pagination limits, idempotency, correlation id). Contracts version 1.1. No shape change. | D-023 | F12 |
| 2026-12-15 | none | F11 uses C4 and C9 as written; table definitions recorded in CODEMAP (ADR D-022) | D-022 | F11 |
| 2026-12-15 | all | **Frozen at 1.0.** Additions only: `APPROVAL_REQUIRED`/`VALIDATION_FAILED` usage (C2), lifecycle implemented (C9), STEP in the FreeCAD capability report (C8), runtime op `export_step` (C13), plan-expectation check ids and status `unmeasured` (C14). No shape broken. | D-021 | F10 |
| 2026-12-15 | none | F09 uses C3, C6, C9 as written; no contract change (ADR D-020 records agent decisions) | D-020 | F09 |
| 2026-12-14 | C1–C4 | Implementation pointers only (module names, `ok_result` constructor name). No shape change. | D-011 | F01 |
| 2026-12-14 | C13, C14 | Request path via env var `CADSTUDIO_REQUEST_FILE`; optional `tolerances` in request; primitive check ids listed. Contracts version 0.2. | D-013 | F02 |
| 2026-12-14 | C2 | `LLM_UNAVAILABLE` / `LLM_OUTPUT_INVALID` behavior, privacy refusal uses `PERMISSION_DENIED`. Contracts version 0.7. | D-019 | F08 |
| 2026-12-14 | C7, C8, C13 | Adapter models and implementation pointers; `reasons` in the capability report; read-only `probe_runtime` operation. Contracts version 0.6. | D-018 | F07 |
| 2026-12-14 | C5, C13, C14, C15 | `add_pad`/`add_pocket` are new protocol operations (legacy kept); C13 gains optional `source_document_path`; C14 gains sketch/pad/pocket check ids; C15 finalized. Contracts version 0.3. | D-014 | F03 |
| 2026-12-14 | C5, C14, C15 | `add_hole`/`create_fillet`/`create_chamfer`/`modify_parameter` are new protocol operations; `EdgeSelector` documented; C14 check ids; C15 adds `body.holes`, fillet/chamfer features. Contracts version 0.4. | D-015 | F04 |
| 2026-12-14 | C6 | Reference syntax, derived status, `coordinate_system`, `blocked_by`, `x_*` extensions, supported types and operation mapping. Contracts version 0.5. | D-017 | F06 |
| 2026-12-14 | C5 | Filled the existing-name mapping (`add_pad`/`add_pocket` map to `create_*` and `append_*`; 7 names not implemented). Locked by `tests/unit/test_contract_c5_names.py`. No name renamed. | D-010 | F00 |

## Open issues and tech debt

| Found in | Issue | Severity | Planned fix |
|---|---|---|---|
| CH-1L | Windows never verified; deferred by owner, not blocked. The Windows steps in BLUEPRINT §8.3 are unrun, and F33, F34 and later specs still name the Windows machine in their real-acceptance lines. | medium | When a Windows machine is available; the spec wording is revisited at each feature's `/start-feature` |
| F33-S7 | FreeCAD 1.1.4 (Linux) segfaults at process exit when a saved file with a TechDraw view named `detA` or `dA` is reopened. `view_detA`, `detX` and `x` did not crash in one run each; intermittent; cause not isolated. Repro key lines: F33 spec, section 0 "Repro key lines" (scripts in git-ignored `output/spike_f33/names.py`). | medium | F33 Step 3: all TechDraw names `view_<id>` (guard, tests 6); outputs verified by reading back, never by exit code |
| F33-K2 | Audit K-2: the ISO sheet uses the third-angle layout and states no projection (F24 shim keeps `third_angle` so F24 output does not change). Fixing it to first-angle for ISO is a **visible output change** (ADR D-046 point 4). It is not done inside Step 2. The owner approves the step that flips it, and the F24 fixtures and flagship SVG are regenerated then. | medium | Owner approval at the Step that flips the default (planned in Step 2g or Step 6, to be stated in the step plan) |
| F33-DATA | Existing F24-era drawing data must load in v2 (ADR D-046, point 2). Test: `tests/unit/test_drawing_model_v2.py`. If a stored shape cannot load, stop and tell the owner before changing it. | high | Each Step 2 commit keeps the test green |
| F33-SYMBOL | ISO 5456-2 graphic projection symbol: orientation not confirmed offline (sources conflict). The title block carries the **text label** `FIRST ANGLE PROJECTION` / `THIRD ANGLE PROJECTION` (`projection_label`, tied to the arrangement by a test). The graphic symbol ships only after an owner check against the standard (ISO 5456-2 or IS/SP 46). | medium | Owner check of the graphic symbol before it is drawn (Step 2g or later) |
| F33-LEFT | RESOLVED 2026-12-22 (ADR D-046 amendment): `left` added to the model's `ViewDirection`; the C13 runtime keeps the F24 literal until Step 3 maps it (F33 spec Step 3 item 10). | — | Closed |
| F33-2D | Section and detail **proposals** are done in 2d (`proposals.py`). Their **placement on the sheet** (beside the base view along the cut; near the anchor) is not done: `place_views` does not place sections or details yet. | medium | Step 2g or Step 3, decided at that step's start |
| F33-DETAIL-SCALE | RESOLVED 2026-12-22: the detail ratio is absolute, relative to the real part (ISO 5455). Ø1.5 at 1:2 gives 5:1 and draws 7.5 mm, as the spec's test 4 says. The code had multiplied the sheet scale in (label 10:1); fixed in `proposals.py`, with hand tests for label and drawn size. | — | Closed |
| F33-HATCH | Section hatch (45 degrees), cutting-plane line with arrows and detail circle are not drawn. The model has no cut-face, cut-line or detail-circle data (C15). Needs an ADR addendum for optional fields on `ViewModel` and the runtime data (Step 3). | medium | F33 Step 3, after the ADR addendum (next steps 1 and 2 in the WIP block) |
| F33-NOTES-LAYOUT | The notes block is drawn top left but neither the layout (`layout.py`) nor a check reserves room for it. A notes-versus-view clearance check would need a new C14 id (ADR). | medium | Owner decision (WIP question 6); else layout reserves notes space |
| F33-INSP-1 | `inspect_document` (Body path) silently drops counterbores, countersinks and stepped bores (`_measure_holes` ignores them). 2d reports them as `needs_input` for any part with holes. Fix needs a C15 addition (ADR) or the F22 recognizer on the Body path. | medium | Owner decision; ADR before the inspection changes |
| F33-INSP-2 | `inspect_document` does not return pocket position or profile. Pocket sections are `needs_input` (`pocket_position`). | medium | Owner decision; C15 addition with ADR |
| F33-DEPTH-MODEL | `DimensionModel` does not accept kind `depth`, and its axis rule needs an axis for non-diameter kinds. Planned depth dimensions cannot reach the adapters until this changes. | medium | ADR amendment in F33 Step 3, before any adapter draws depth |
| F33-DXF-POSDIM | The DXF omits hole position dimensions: TechDraw's headless writer cannot write circle centres, so the app does not draw them into the DXF (D-048 addendum 1). The SVG and PDF carry them. Reported as `report.dxf_omitted` and warning `DXF_OMITS_DIMENSIONS`. | low | Revisit when a headless TechDraw can write position dimensions, or when the app can draw them as text (needs an ADR) |
| F33-WIRE | The 2d to 2f rules are pure functions. Nothing calls them yet: no runtime op draws grouped callouts, side holes, depth, the title block, notes, hidden lines, sections or details. The adapters and runtime do this in Step 3. | high | F33 Step 3 |
| F00 | `CADExecutor.run_macro` returns no `log_file`; `create_box` error says `Check log: None` | low | F02 |
| F00 | `ConeParameters` / `CreateConeOperation` lack `strict=True`, unlike other creation schemas | low | F01 or F02 |
| F00 | Ruff runs only `E4,E7,E9,F`; import sorting, bugbear, pyupgrade and RUF022 (36 findings with defaults) deferred | low | separate chore |
| F00 | Tests flat in `tests/`, not the CLAUDE.md folders (`unit/ adapters/ agent/ api/ e2e/`); only `tests/unit/` exists | low | move each folder with its feature |
| F00 | Test runs write real `.FCStd`/`.STEP` into `output/` (218 files at F00 start) | low | F05 |
| F00 | `ruff format --check .` fails on 38 files; not enforced, not reformatted | low | dedicated formatting commit |
| F00 | `DocumentManager.apply_pad` and `apply_pocket` duplicate about 150 lines | medium | F05 |
| F00 | Import-time side effects: `document_action_registry` and `cad_service` create `DocumentManager` → `CADExecutor` (resolves FreeCAD, creates `output/`) | low | F01 or F11 |
| F00 | Not verified on Windows (CLAUDE.md dev machine); `find_freecad_cmd` Windows paths unexercised | medium | first session on Windows: run `python scripts/doctor.py` |
| F00 | `AppendPadOperation` not in the creation union `CADOperation`; intentional, undocumented | low | F03 |
| F00 | `add_pad` / `add_pocket` (C5) have no single operation name (D-010) | low | F03 decides |
| F00 | Stray older checkout at `/home/dark-nik/agentic-ai-cad-automation/` with its own `scripts/freecadcmd`; not used here | low | none |
| F00 | `doctor.py` FreeCAD check uses `FREECAD_CMD` strictly but the executor falls back to `PATH`; behavior difference kept on purpose | low | revisit in F07 |

| F01 | `from_legacy_result` takes only the executor report dict; `CADService` raises `CADServiceError` instead, so service failures are not yet converted | low | F02 (executor) and F07 (adapter) |
| F01 | `configure_logging()` and `load_settings()` are not called by any app entry point yet | low | F02 wires logging into the executor |
| F01 | ~~Redaction matches by key name only, not by value~~ Resolved in F30 (`scrub_text`, known shapes only, register L-02) | low | revisit with F08 (LLM gateway handles keys) |
| F01 | "Tests pass without FreeCAD" was verified with `-m "not freecad"` (196 passed, 15 deselected), not by uninstalling FreeCAD | low | first Windows or no-FreeCAD machine run |
| F01 | `common/errors.py` `HTTP_STATUS` values are a judgement call (ADR D-011) | low | review at F12 (API) |

| F02 | Only primitives (box, cylinder, sphere, cone) use the C13 protocol; legacy `create_*` ops, sketch/pad/pocket and `DocumentManager` still use the old macro path and dict results | medium | F03/F05/F07 migrate |
| F02 | `OperationRegistry` / `CADService` do not yet call `PrimitiveExecutor`; nothing in the API uses envelopes yet | medium | F07 (adapter) |
| F02 | Timeout test uses 0.05 s; Snap launcher refuses signals briefly after start, so `kill_process_tree` retries (up to ~5 s) | low | none |
| F02 | Snap FreeCAD cannot read `/tmp`; workspace must be under home. Not checked on Windows | low | Windows session |
| F02 | Idempotency records are plain files without locking; concurrent calls with one id can race | low | F11 |
| F02 | `.FCStd` check is exists + zip only; no second independent FreeCAD reopen of the saved document | low | F03 `inspect_document` |

| F03 | Each modeling step writes a new `.FCStd` (source never modified); no staging or revisions yet | medium | F05 |
| F03 | Sketch vocabulary lacks tangent, perpendicular, parallel, angle, point-on-object, construction geometry and datum-plane creation | low | F04 or later as needed |
| F03 | `PrimitiveExecutor` now runs primitives and modeling ops; legacy `inspect_document` (DocumentManager) has a different shape from C15 | low | F07 |
| F03 | Pad has no through-all / up-to-face; a sketch with free DoF may pad with a warning only | low | revisit in F06 (CAD-IR checks) |
| F03 | Modeling runtime code is in one growing file `freecad_runtime.py` (about 800 lines) because FreeCAD's interpreter cannot import repo modules | low | split in F07 if a safe import path is found |

| F04 | Hole sketch sits on a fixed plane offset; a later pad-length change leaves the hole short (only warned: `SKETCH_PLANE_NOT_FOLLOWING`) | medium | F06 (CAD-IR derives plane from dependencies) or F21 |
| F04 | `freecad_runtime.py` is now about 1250 lines; the 4 new handlers add about 450 | low | split in F07 if a safe import path is found |
| F04 | Hole placement faces only ±Z top/bottom; other faces need `plane` + `plane_offset` | low | as needed |
| F04 | Fillet/chamfer only validate "volume decreased" and edge count, not an analytic volume; no variable radius or chamfer angle | low | F06 checks |
| F04 | No hole-pattern kind beyond rectangular grid (out of scope by spec) | low | none |

| F05 | Revision store is not yet used by `CADService`/`DocumentManager`/the API; they still write into `output/` | medium | F07 (adapter) and F10 |
| F05 | Staging folders are not garbage-collected after a caller crash; orphan `rNNNN.FCStd` files are only replaced on the next promote | low | F11 |
| F05 | Stale-lock pid probe is POSIX only (Windows uses age, 600 s); not verified on Windows | low | Windows session |
| F05 | Checksum/integrity failures use `INTERNAL_ERROR` + `details.reason` (no C2 code) | low | add a code via ADR if F12 needs a distinct HTTP status |
| F05 | Manifest is trusted; only revision files are checksummed (manifest tampering undetected) | low | F11 / F30 |

| F06 | `constraints` and `validation_expectations` are stored but not translated or checked | medium | F10 (validation) |
| F06 | Translation is a linear chain: no branching history, no primitive mixed with sketch/pad features | low | revisit with F23 or when needed |
| F06 | Sketch position is pinned with `fix`, not a parameter; such sketches are `limited` | low | F21 |
| F06 | Hole `face: top` is resolved at execution time, so the F04 `SKETCH_PLANE_NOT_FOLLOWING` caveat still applies | medium | F21 |
| F06 | Feature parameter shapes (selector, placement) are checked only at translation, by the operation schemas | low | F09 if the agent needs earlier errors |

| F07 | `CADService` and legacy registries are not behind the adapter (adapter wraps `PrimitiveExecutor`); legacy API routes still return dicts | medium | F10/F12 |
| F07 | No STEP/IGES export or import; FCStd export is a file copy | low | F22 |
| F07 | `inspect_document`/`validate_document` need a PartDesign Body; primitive-only documents return `NOT_FOUND` | low | F10 or F22 |
| F07 | Capabilities are probed once at `connect` and cached; a FreeCAD upgrade needs reconnect | low | none |
| F07 | `FreeCADAdapter.export_document` calls `PrimitiveExecutor._document_path` (private) | low | make it public when touched |
| F07 | `doctor.py` vs executor FreeCAD path lookup difference (F00 note) not revisited | low | F11 or doctor rework |
| F07 | Agent-side isolation test skips `agent_core`/`llm_gateway` until they exist | low | active automatically in F08/F09 |

| F08 | Cloud providers are stubs (no real Anthropic/OpenAI call) | low | when a feature needs them |
| F08 | No streaming, no token-count estimation before a call (context overflow surfaces as a provider 4xx) | low | F16 / F09 if needed |
| F08 | `configs/model_providers.yaml` default model `llama3.1:8b` is not installed on the dev machine (has `qwen3:30b-a3b`); set it before real use | low | F09 |
| F08 | Repair makes a second full-price call; usage sums both. No cost/budget limit yet | low | F10 |
| F08 | ~~Text scrub covers `sk-` keys and `Bearer` tokens only~~ Partly resolved in F30: log text and exceptions are scrubbed for more shapes (L-02); the gateway's own prompt scrub was not changed | low | F30 |

| F09 | Ollama golden pass rate not measured: the live run was aborted after over 20 min on `qwen3:30b-a3b` (2 calls per case) | low | run `-m ollama` with a smaller model or fewer cases |
| F09 | Prompts untuned against a real model; extraction needs span/number discipline that small models may miss | medium | F10 / prompt tuning after the pass rate is known |
| F09 | Attachments are plain text only; no PDF/drawing parsing | low | F25 |
| F09 | Hole positions from offsets are not expanded to coordinates; `hole_reference` is not tied to a CAD-IR coordinate system | medium | F10 |
| F09 | `modify_parameter.new_value` accepts lengths only (no angles or counts) | low | F21 |
| F09 | Fractions ("1 1/2 in") are not read as numbers; the value is asked again | low | as needed |
| F09 | Clarification answers are keyed by field name; the UI must send those keys | low | F16 |

| F10 | ~~Only create_mounting_plate, create_box, create_cylinder can be executed; `modify_parameter` and `inspect_document` intents stop with `CAPABILITY_UNSUPPORTED`. Modifying an existing document through F05 staging is not wired~~ Resolved in F21 for `modify_parameter` (change requests); `inspect_document` intent still unsupported. | medium | F21 / next agent feature |
| F10 | Edge-offset layouts support exactly 4 corner holes; other counts need explicit positions | low | as needed |
| F10 | FreeCAD box/cylinder documents cannot be re-inspected (F07); validation uses the operation's own report and says so | low | F22 or inspect for primitives |
| F10 | STEP export is verified by re-reading it in FreeCAD (volume), not by a full geometric round-trip; no IGES or import | low | F22 |
| F10 | Not run against a real model: the live Ollama path (`python -m agent_core.cli`) and the F09 golden pass rate are unmeasured; configured model `llama3.1:8b` is not installed here | medium | prompt tuning / first live session |
| F10 | `ExecutionDeps.adapter` is one already-connected adapter; no routing between adapters in a run (out of scope) | low | F28 |
| F10 | Scratch documents `<tag>_sN` stay in the adapter workspace after a run (revisions are separate); no cleanup | low | F11 |
| F10 | CLI keeps the checkpoint in memory; a pending approval does not survive a CLI restart (`sqlite_checkpointer` exists) | low | F12 / F16 |
| F10 | Audit events hold the plan and operation ids; file sink is not tamper-evident | low | F11 / F30 |
| F10 | `hole_reference` plate_edges with explicit positions is read as measured from the lower-left corner | low | F16 (ask in UI) |

| F11 | ~~`DbRevisionStore` acts for one fixed actor~~ the actor is now the authenticated user; the service gate checks membership and role (F14) | — | done |
| F11 | Only SQLite runs the full suite; PostgreSQL is verified for migrations only (`-m integration`) | low | F12 CI or first PostgreSQL deployment |
| F11 | Job, change-request and impact-report tables have only generic repositories; no job state machine | low | F13, F21 |
| F11 | Retention fields (`retain_until`, `projects.retention_days`) exist but nothing purges or sets them | low | F30 |
| F11 | `audit_logs` are append-only by repository convention, not tamper-evident (no hash chain, no DB trigger) | low | F30 |
| F11 | Staging folders and scratch documents are still not garbage-collected (F05/F10 notes); F13 did not add a cleanup job | low | F30 or F27 |
| F11 | The CLI still uses the filesystem store and file audit sink; no flag selects the database yet | low | F12 |

| F12 | ~~Requests run synchronously inside the HTTP call~~ fixed in F13 (jobs, HTTP 202) | — | done |
| F12 | Concurrent first calls with one `Idempotency-Key` can create two resources | low | F13 (unique reservation before create) |
| F12 | Document `inspect` returns stored facts, not a live CAD re-inspection; export is `FCStd` only | low | F22 / F23 |
| F12 | Oversized upload is 422 `INVALID_PARAMETERS` (no 413-style code in C2); `HTTP_STATUS` review item from F01 not changed | low | ADR if F15 needs it |
| F12 | Migration 0002 verified on SQLite only | low | next PostgreSQL run (`-m integration`) |
| F12 | No API test drives the FreeCAD adapter end to end; ~~actor is fixed `usr_local`~~ fixed in F14; rate limiting only on auth routes | low | F30 (limits) |
| F12 | Adapter/model are connected lazily and shared in-process; a failed FreeCAD connect is retried each call (now inside the worker, so the job fails with `SESSION_UNAVAILABLE`) | low | F19 |

| F13 | The queue is in-process: a restart fails a *running* job (`worker_lost`) and the user must resubmit; paused jobs survive. No separate worker process | medium | revisit with F19 (bridge) / F27 (batches) |
| F13 | Cancel inside one long CAD call kills the process, but between graph nodes the check is cooperative: a cancel during `execute` of a multi-step plan stops at the next launch/node | low | none |
| F13 | WebSocket polls the database every 0.2 s per open stream; no in-memory fan-out | low | F16 if many viewers |
| F13 | ~~WebSocket/job actor is the fixed local actor~~ fixed in F14 (token on the socket) | — | done |
| F13 | Event rows are never purged (`retain_until` unused); `progress` emits one row per graph node | low | F30 |
| F13 | `POST /jobs` is only a second door to `POST /requests`; no job kind other than `agent_request` yet | low | F21, F27 |
| F13 | Job-level timeout is per segment, not per whole request; default 900 s | low | as needed |
| F13 | Cancel test with MockAdapter proves "no revision row added"; the FreeCAD job test covers completion only, not a cancelled real FreeCAD run | low | next FreeCAD session |

| F14 | No invite/member-management API, password reset, e-mail verification, MFA or SSO; users join an organization only by a database row | medium | F18 (screens) / later |
| F14 | Rate limiter and signing secret are per process; `HS256` shared secret | low | F30 |
| F14 | `auth_events` is append-only by convention, not tamper-evident; expired sessions are never purged | low | F30 |
| F14 | Project-level membership does not exist: access is by organization role only | low | when finer sharing is needed |
| F14 | `DbRevisionStore`/job workers still take an actor string and do not re-check the role (the service gate runs first) | low | F30 review |
| F14 | Legacy routes are local-mode only (shared output folder, no project scope); they are not migrated to projects | low | remove with F20 |
| F14 | Migration 0004 and the `member` -> `engineer` rename verified on SQLite only | low | next PostgreSQL run |

| F16 | No token streaming from the backend: assistant text is revealed on the client; live feedback is the tool-step row | low | when the gateway streams (F08 note) |
| F16 | A reloaded conversation rebuilds from request views: finished steps show the plan's operations, not the original node timeline; an answered clarification card is not shown again | low | F18 if history needs events |
| F16 | Working project is "the first project" (or "My designs", created on first send); no project switcher | medium | F18 |
| F16 | ~~Edit sends changed parameter ids as answers; only parameters whose id equals a requirement field work end to end (true for the plate plan)~~ Resolved in F21 for change plans (Edit sends `new_value`); plate plan unchanged. | low | F21 |
| F16 | ~~Plan card for a plan that modifies an existing document shows `expected_outputs` as "What will change", not a real before/after (modify intents cannot execute yet, F10)~~ Resolved in F21 (impact report with a real before/after). | medium | F21 |
| F16 | Attach menu items are disabled ("not available yet"); no file or drawing intake | low | F22 / F25 |
| F16 | `GET /requests` loads the conversation title and text per row (N+1 queries, limit 500) | low | F30 |
| F16 | Stop is proven by a mocked stream in the browser and by F13 server tests; no browser run cancels a real FreeCAD job | low | first FreeCAD UI session |
| F16 | The `confirmed` ticks for assumed values are local to the card (lost on reload); the server does not record which values the user confirmed | medium | F21 (change requests) or F30 |
| F16 | The "Open preview" row for narrow screens (F15 issue) is still missing; panel tabs still empty | low | F17 |

| F15 | Refresh token is kept in `localStorage` (readable by page scripts); an httpOnly cookie needs a backend change | medium | F30 |
| F15 | ~~Composer is visual only~~ wired in F16 (send, Stop, chips, recents); sidebar projects list stays empty until F18 | — | done / F18 |
| F15 | Screenshot baselines are Chromium on Linux only; 1024 px has a behaviour test but no baseline; Windows not run | low | first Windows session / F18 |
| F15 | No ESLint or Prettier for the web app; `tsc --noEmit` strict is the only static check | low | add with F16 if wanted |
| F15 | Panel tabs hold empty states only; no 3D viewer; no "Open preview" row in the conversation for narrow screens | low | F16 / F17 |
| F15 | Sign-in screens have no password reset or invite flow (API has none, F14) | low | F18 |
| F15 | Node 22 was installed by hand into `~/.local/node`; `doctor.py` does not check for Node | low | F31 / doctor rework |

| F17 | Preview detail is fixed (deflection `max(0.2 % of bbox diagonal, 0.01 mm)`); a smooth curved model may look faceted and a very detailed one above 200000 triangles gets no preview (clear error, native file unaffected) | low | tune or add a level-of-detail setting if users hit it |
| F17 | The viewer is one mesh with one color: no per-feature highlight, no selection, no section view; the feature tree is not linked to the model | low | F21 (change impact) |
| F17 | The real-API browser test uses a stub adapter that writes a block mesh, not FreeCAD; the real mesh is tested only server side. No browser run shows a FreeCAD-made preview | medium | first FreeCAD UI session |
| F17 | WebGL screenshots are software-rendered Chromium on Linux (tolerance 3 % of pixels); GPU or other OS may need baseline review. Viewer keyboard (arrows pan, Shift+arrows orbit) not tested on touch | low | first Windows session |
| F17 | History tab lists revisions of the document named in the plan; it has no restore or compare action, and the Files tab lists only this request's artifacts, not older revisions | medium | F18 |
| F17 | Model-less results (primitives that cannot be re-inspected, F10) have no feature tree; the tab says so | low | F22 or inspect for primitives |
| F17 | Every `GET` of a request view re-reads the checkpoint; the panel does not refresh itself if the user's data changes elsewhere | low | F18 |
| F16 | ~~The "Open preview" row for narrow screens is missing~~ added in F17; panel tabs are filled | — | done |

| F18 | Rollback and revision list exist, but no standalone promote or staging API; promotion happens only by approving a request | low | F21 if change requests need it |
| F18 | Diff shows validation checks and file facts only; parameter values are not stored per revision | medium | F21 |
| F18 | `GET /organization` uses the caller's first membership: a person who belongs to several organizations cannot pick one; no invites, member removal, password reset or e-mail | medium | F30 / when sharing grows |
| F18 | Dashboard reads documents and jobs of the 5 newest projects with one request each (client side); the job list polls every 3 s, no push for the list | low | add a summary endpoint if projects grow |
| F18 | Job page has no link to its conversation (the job view has `request_id`, the request list has `conversation_id`; no lookup route) | low | F21 |
| F18 | Screen baselines use fixed mocks and the real-API tests use a stub adapter; no browser run on FreeCAD, Windows or other browsers. Older shell baselines were not regenerated: they stayed within the 1 % tolerance after the sidebar gained project links | low | first FreeCAD UI / Windows session |
| F18 | `GET /diagnostics/environment` runs the whole doctor (FreeCAD probe, about 1 to 3 s) on every call, no caching | low | F30 |
| F18 | Audit viewer shows data as `key: value` text, no per-kind formatting; filters are exact match on kind and actor | low | as needed |
| F15 | ~~Sidebar projects list stays empty until F18; sign-in has no password reset~~ project list and switcher added in F18; password reset still missing | — | F30 |

| F19 | Pairing UI and device list screen do not exist (API and CLI only); F20 did not build them (shell shows status only) | medium | later |
| F19 | An existing revision cannot be uploaded to the bridge, so modifying a document on a bridge is not possible (also blocked by F10 modify intents) | medium | F21 |
| F19 | Rate limiters, the unauthenticated-socket counters and the connection registry are per process; two server processes cannot reach each other's bridges (revocation is still noticed through the database) | medium | F30 |
| F19 | uvicorn buffers up to `--ws-max-size` (default 16 MiB) before the app can reject a frame; the deployment must set 1048576 | low | F31 (packaging) / F30 |
| F19 | `bridge_*` events live in `auth_events` (append-only by convention, not tamper-evident); no per-command audit row in the project `audit_logs` | low | F30 |
| F19 | Received files in `<workspace>/bridge_cache` are removed only on the next hub start when older than a day | low | F30 |
| F19 | One command at a time per bridge and a 4-command limit per device; no streaming progress from the bridge during a long operation (only the final result) | low | as needed |
| F19 | The status port token is printed to the console; Windows credential file permissions rely on the user profile ACLs; not run on Windows; no mutual TLS | low | F20 / F30 |
| F19 | The job's `adapter_id` is stored as `bridge`, but revisions record the bridge's real adapter (`freecad`), so the document list shows `freecad` | low | none |

| F20 | Windows not run (shell, gateway, tray, file dialog, QtWebEngine packaging); verified offscreen on Linux with `--no-sandbox --disable-gpu` only; no run on a real display | medium | first Windows session / F31 |
| F20 | The 3D viewer (WebGL) is not exercised inside the shell: offscreen has no WebGL, so the model view shows its fallback there; screenshot parity covers sign-in and register only (public pages), not signed-in screens | medium | first session on a real display |
| F20 | No settings screen or pairing UI: the bridge status URL and token are edited in `settings.json`; the F19 pairing and device list screen still do not exist | medium | F21+ / F31 |
| F20 | Changing the server from the error panel restarts the gateway; if the local port changed the user must sign in again; the shell only reads status and never starts the API or the bridge | low | F31 (packaging, auto-start) |
| F20 | Model kind in the status strip works only where `/diagnostics` answers without a token (single-user local mode); otherwise the chat chip is the only place | low | as needed |
| F20 | `desktop:file-chosen` is handled only on the project page; elsewhere the menu says to open a project first; Qt's `deleteLater` is reachable on the channel object (can only remove that object) | low | none |
| F20 | The gateway buffers nothing but the 50 MiB upload limit is checked by the API, not the gateway; `Cache-Control` is set but there is no Content-Security-Policy | low | F30 |
| F20 | Window close quits the app; no minimize-to-tray; tray not available on every Linux desktop (shell then runs without it) | low | F31 |
| F20 | Repo incident: 18 zero-byte git objects, an empty `dist` and one empty file appeared once during the session; cause unknown | low | watch; `git fsck` |
| F14 | ~~Legacy routes are local-mode only~~ not removed by F20 (spec did not ask); still pending | low | F30 |
| F21 | Self-approval: an engineer can create a change request and approve their own impact report (reviewer and above may decide, ADR D-032). Plan approval has the same gap. No rule that the approver differs from the creator | low | F30 |
| F21 | Change-request dry run and apply run synchronously inside `POST /changes` and `.../approve` (3 FreeCAD calls; about 0.7 s dry run, about 1 s apply, measured on Linux with a 14 KB plate). Each CAD call is capped at 30 s (`change_call_timeout_seconds`), worst case about 90 s. Not tested on large or complex models or on Windows. Whether it needs the job system (new job kind, progress events) is open | medium | F27+ (batches) or when a large model is slow |
| F13 | Flaky: `tests/api/test_flow.py::test_reject_ends_without_execution` failed once in a full run (view showed `awaiting: None` while the job was already `needs_clarification`); passes alone 5/5 and on the F20 commit 3/3. Suspected race in `settle` in `tests/api/api_support.py`. Parked, not fixed | low | when it recurs |
| F13 | Flaky (second timing flake in job/approval tests, seen in F21): `tests/api/test_jobs.py::test_cancelling_a_job_that_waits_for_approval_rejects_the_plan` failed once in a combined `tests/api` + `tests/agent` run, then passed 14/14 three times alone. Both flakes wait on a job or request view reaching a state (`settle`, event polling at 0.02 s) while a worker thread runs, so a shared cause is plausible (view read before the job's last write, or worker/test thread ordering). Not investigated; parked | low | investigate both together if either recurs |
| F21 | Agent approve: `ServiceChangeGateway` runs `ChangeService` as the request creator (`job.created_by`), not the person who approved the plan in the UI; the audit row names the creator | low | F30 |
| F21 | Scratch documents `chg_*_base`, `_chg`, `_r` stay in the adapter workspace after a dry run or apply (same as the F10 staging-copy issue) | low | F31 or a workspace cleanup chore |
| F21 | Decision, not a bug: a hole that a change removes from the result is a `HOLE_LOST` warning, not a failure (D-032). Revisit if reviewers want a hard stop | low | review with F23 |
| F21 | Only one length parameter per request; angles and counts are rejected; no add or delete of features; no change on a bridge device (no `DocumentImporter`) | medium | later feature |
| F21 | Assemblies, drawings, existing exports and cross-document references are always `not_analyzed` (analyzers register through `register()`) | medium | F23, F24 |
| F21 | Ollama golden-pass-rate and Windows were not run (F21 does not touch the LLM path; no Windows machine) | low | first Windows session |
| F13 | Flaky (third and fourth timing flakes in job/approval/event/cancel tests, seen in F21): `tests/api/test_jobs.py::test_the_websocket_streams_events_and_a_reconnect_gets_only_the_missed_ones` failed once in a full run (`not integration and not ollama`), passed 5/5 alone right after. Failure output was not inspected. **Four flakes now (`test_flow.py::test_reject_ends_without_execution`, `test_jobs.py::test_cancelling_a_job_that_waits_for_approval...`, this one, and `test_jobs.py::test_cancel_kills_the_cad_process_and_saves_no_revision` seen once at the end of F21, passing alone 3/3 and in 3 of 3 later combined runs) in job, approval, event and cancel tests: recommend investigating the shared root cause, most likely a wait or settle pattern in the test harness (`settle` in `tests/api/api_support.py`, polling at 0.02 s while a worker thread runs), as its own piece of work, not inside any feature.** | medium | own chore, before F27 |

| F22 | Recognition v0 is a guess: no blind-hole bottoms other than flat, no countersink or counterbore, patterns, fillets or pockets; skipped above 2000 faces. Guard thresholds (0.01 and 0.1 mm, 0.5 degrees) were chosen on synthetic solids, not tuned on real imported parts | medium | tune on real STEP files from users |
| F22 | IGES import works only when the faces close one watertight shell; surface-only IGES is `IMPORT_FAILED`. Multi-solid STEP is kept as one shape with a warning; assemblies, colors, layers and PMI are not read | medium | F23 |
| F22 | Scratch documents `imp_*` and `exp_*` stay in the adapter workspace, and converted exports under `<workspace>/conversions` are never purged | low | F31 or a workspace cleanup chore |
| F22 | Provenance of stored revisions lives inside `validation_report` JSON (no column); older revisions report `unknown`. Export of a stored document runs synchronously inside the request, like F21 | low | when a column or job is needed |
| F22 | The UI's short format texts duplicate the server's `CONVERSION_LIMITS` (a test checks their wording only); import and export through a bridge are not supported; no agent intent for import or export | low | when needed |
| F22 | Recognition guards were checked on FreeCAD 1.1.4 on Linux only; Windows, PostgreSQL and Ollama not run | low | first Windows session |
| F22 | Caution for F23 and F24: a recognized `extrusion` is not a plain rectangular prism (rounded corners, slots and through-holes qualify). Use end-face loop geometry and `profile_loops`, not the label alone | medium | F23, F24 (may need an outline-detail contract extension) |

| F23 | Degrees of freedom are computed from joint types assuming independent joints; FreeCAD gives none. Redundant or conflicting joints show only as a negative `raw` count and a failed joint gap, not as a solver diagnosis | medium | when FreeCAD exposes DoF or a rank check is worth building |
| F23 | The solver returned code 0 for a joint that could not hold, so correctness rests on re-measuring every joint's connector gap. Only checked on FreeCAD 1.1.4 on Linux; a newer FreeCAD may behave differently | medium | first Windows session / FreeCAD upgrade |
| F23 | Joint vocabulary is `fixed`, `revolute`, `slider` on planar faces only. No cylinder or edge selectors, no offsets, angles or limits; the in-plane rotation of a face joint comes from FreeCAD's own face frame, not from a parameter | medium | later feature, with an ADR |
| F23 | No agent intent, API route, UI screen or persistence for assemblies; assembly operations are reachable only through the adapter. The optional `assemblies` change-impact analyzer was not built (nothing stored to read), so impact reports still say `assemblies: not_analyzed` | medium | later feature (F27 or a follow-up) |
| F23 | `assembly_plan_risk` (read, low, high) exists and is tested, but no planner calls it | low | with the agent intent |
| F23 | A failed `add_joint` leaves its saved document in the workspace (the executor reports failure but the file stays); assembly step documents `asm_N` are never purged (same as F10, F21, F22 scratch documents) | low | F31 or a workspace cleanup chore |
| F23 | Components must be one solid with the root object at its origin; nested assemblies, multi-solid parts and displaced roots are refused. Source part is re-hashed but there is no automatic re-link when the part gets a new revision | low | when assemblies are stored in projects |
| F23 | Interference uses the poses stored by the last solve (it does not re-solve) and the rounded-corner test has no slot. Not run through the bridge, on Windows or on PostgreSQL | low | as needed |

| F24 | Position dimensions are not TechDraw objects (TechDraw cannot dimension a circle center headless); they exist only in the app drawing model and the SVG/PDF. The saved drawing document opened in the FreeCAD GUI shows length and diameter dimensions only | medium | when a TechDraw cosmetic vertex route is proven |
| F24 | Fixed layout only: third-angle style, horizontal dimensions stack below and vertical ones to the left, no collision avoidance, no chains, tolerances, GD&T or company templates; repeated values on symmetric parts are dimensioned once per hole; hidden lines are not drawn; the title block is minimal (title, source and hash, scale, sheet) | low | later drawing feature |
| F24 | Verified on FreeCAD 1.1.4 on Linux with the TechDraw workbench only; Windows, other FreeCAD versions and a FreeCAD without TechDraw (capability rows are unit tested, no process) not run | medium | first Windows session / FreeCAD upgrade |
| F24 | `drawings` change-impact analyzer not built (nothing stored): impact reports still say `drawings: not_analyzed`. No agent intent, API route, UI or project storage for drawings; exports are written under `<workspace>/exports` and never purged | medium | F27 or a follow-up |
| F24 | Holes are dimensioned only on the top view and only for Z-axis holes; a hole on a side face is skipped with a reason. Parts without a PartDesign Body (primitives) cannot be planned because `inspect_document` needs a Body (F07 note); an imported geometry-only part has no `body.holes` | low | with F25 / when needed |
| F24 | A failed `add_dimension` or `add_view` leaves its saved document in the workspace, and drawing step documents are never purged (same as F10, F21, F22, F23) | low | F31 or a workspace cleanup chore |
| F24 | Each drawing step is one FreeCAD process (a fraction of a second each on Linux, about 6 s for the whole flagship test); the flagship needs 19 calls (1 create, 2 views, 15 dimensions, 1 export); no batching operation | low | when a large drawing is slow |
| F13 | Flaky tests seen again at the start of F24: `tests/api/test_flow.py::test_reject_ends_without_execution` and `::test_a_stale_plan_hash_is_refused_and_nothing_runs` each failed once in an unmarked run, then passed in the next full run. The recommendation to investigate the shared wait or settle pattern stands | medium | own chore, before F27 |
| F25 | ~~PDFs never reach OCR or the vision model~~ **Done in F25:** a PDF whose text layer gives no dimensions gets its page-sized embedded image (`pdf_scan.py`, `pypdf` + Pillow, no rasterizer) read by the OCR path; a logo, stamp or thumbnail is never used (long side at least 1000 px and page-like shape within 20 %), and a text layer with dimensions always wins. Residual: PDFs made of vector outlines (text converted to curves) and scans whose image is not page-sized still give `no_text`; vision proposals work for scans but not for PDFs with a text layer | low | when seen |
| F25 | ~~A sheet whose unit note is not read left every value without a unit~~ Done: a person states the sheet unit once (`set_sheet_unit`; graph reply `unit`, API `unit`, CLI prompt); it confirms nothing. Scan path after that decision: 7 clean correct, 4 flagged recoverable, 0 silent wrong (report) | — | done |

| F25 | Web card not built (side-by-side source and items, provenance chips, keyboard operable). The API already serves everything it needs: `GET .../drawings/{id}` (items with page fractions, confidence, status, reasons), `.../source` (the original file), the request view `drawing_confirmation`, and `POST .../drawing-confirmations` with `unit`. No UI upload either: the attach menu item is still disabled | medium | F18-style follow-up or F31 |
| F25 | The vision path was never run against a real vision model (none installed; `qwen3` models are text-only); only the fake provider and the Ollama request body were tested. Vision proposals work for PNG/JPEG and scanned PDFs, not for a PDF with a text layer | medium | first session with a vision model |
| F25 | Accuracy is one synthetic drawing made by our own F24 engine (n = 1); fonts, dimension styles, rotated text, tolerances, multiple sheets (page 1 only) and real scans are unmeasured. The OCR rules were tuned on this drawing's three failure types | medium | collect real drawings before trusting the numbers |
| F25 | Only `create_mounting_plate` can be fed from a drawing; width, thickness and hole positions are never assigned by code (the agent asks), hole counts come only from a printed `4x`; dimension lines are not read | low | later drawing feature |
| F25 | Uploaded drawings and their interpretations under `<workspace>/drawings/<project_id>/` are never purged; no retention | low | F30 |
| F25 | Drawing intake is synchronous inside `POST /drawings` (OCR about 1 s for A3 at 200 dpi, not measured on large scans, the 40 MP cap is the guard); not a job | low | when a large scan is slow |
| F25 | The OCR rules (leading zero, merged labels, glyphs, 0.85 floor) and the F09 attachment gate change behavior: any `extracted` value now needs `confirmed`; the older text-attachment path in the web UI has no confirmation step, so an attachment-extracted value stops with `CLARIFICATION_REQUIRED` (attachments are disabled in the UI today) | low | when attachments are enabled |
| F25 | Verified on Python 3.14, Linux, RapidOCR 3.10.1 only; Windows, other OCR versions, JPEG-compressed phone photos not run | medium | first Windows session |
| F13 | Flaky tests seen again during F25: in 6 full runs, 3 had one failure that passed alone and in the next run: `tests/api/test_jobs.py::test_cancel_kills_the_cad_process_and_saves_no_revision`, `test_jobs.py::test_a_job_moves_queued_started_progress_approval_completed_in_order`, and one request-view race (`awaiting: None` while the job was `needs_clarification`). `tests/api` alone passed 146/146 with the optional packages hidden. The shared-cause recommendation stands and is now more urgent: investigate `settle` and the 0.02 s event polling as their own chore before F27 | medium | own chore, before F27 |
| F26 | Flaky (fifth sighting of the F13 timing family): `tests/api/test_flow.py::test_decisions_need_a_pending_question_or_approval` failed once in the first full run at close-out (1 failed, 1341 passed); in 14 isolated reruns it passed 13 times and failed once (the failing run was one of three made after checking out an older commit, and the output does not say which commit it ran on), and the second full run passed 1342/1342. I did not find the cause. It is part of the gate before F27 | medium | the flaky-test chore before F27 |
| F26 | No web UI for knowledge or rule packs; the API serves everything a screen needs. A future UI must show hints as "closest passages, may not be relevant" and must not present the similarity score as a confidence (in the gold set, wrong passages for paraphrase questions scored 0.63 to 0.66, above the nomic floor of 0.6) | medium | F31 or a web feature |
| F26 | Ingestion is synchronous inside `POST /knowledge` (nomic about 13 ms per query, indexing the 12-passage gold set 0.14 s; large PDFs not timed); not a job | low | when a large upload is slow |
| F26 | Deleting a knowledge document marks the row deleted, removes its index entries and files, and keeps the audit entry. Rule pack files are only deactivated, never removed, and old versions stay; there is no retention policy or purge job | low | F30 |
| F26 | Hashing is lexical: paraphrase questions 1/3, nomic also 1/3 on this sample. The gold set is 12 passages from 3 synthetic documents (n = 10 answerable questions), so 8 against 5 top-1 is weak evidence. BGE-M3 was not installed and not measured. Real standards, scanned PDFs without a text layer, tables and other languages are unmeasured | medium | when real documents are available |
| F26 | A hostile passage is shown verbatim as a display quote (never to a model); a UI should render it as plain text | low | with the web UI |
| F26 | Default embedder is Ollama `nomic-embed-text`: without a running Ollama, upload answers retryable `LLM_UNAVAILABLE` and hints are skipped with a note; set `CADSTUDIO_KNOWLEDGE_EMBEDDER=hashing` for offline use | low | |
| F26 | Not run: Windows, a real Chroma on a non-Linux platform, PostgreSQL beyond the one migration test, a very large rule pack or document corpus, the full unit suite with Chroma and python-docx installed in the main venv (they were run in a separate spike venv: 38 passed). The main `.venv` does not have chromadb or python-docx, so the two skipped tests run only there | medium | first Windows session |
| Chore | **Flaky API tests, cause found and fixed (2026-12-15).** Real cause in the server: `AgentRequestService.get` read the graph checkpoint first and the job status second, so a worker that paused the job in between gave a view with `awaiting: None` next to `needs_clarification` (the symptom in `test_reject_ends_without_execution`, `test_decisions_need_a_pending_question_or_approval` and the `to_approval` helper used by many tests). The job status is now read first (a worker writes the checkpoint before it pauses the job), so a paused status always comes with a checkpoint at least as new. A second, separate test race: `test_conventions.py::test_idempotency_key_returns_the_same_request` asserted `provider.remaining == 0` without waiting for the worker; it now settles first. No sleep or retry was added. **Evidence:** before the fix, 1 failure in 24 stress runs (6 parallel loops of `test_flow` + `test_jobs`); a first run of the fix gave 1 failure in 48 full `tests/api` runs (the idempotency test, then fixed); after both fixes 48 of 48 full `tests/api` runs passed with 8 in parallel, and the whole suite passed once (1342 passed, 5 skipped). **Not proven:** the other F13-family sightings (`test_cancel_kills_the_cad_process...`, the WebSocket test, `test_cancelling_a_job_that_waits...`) were never reproduced, so they may have a different cause; 48 clean runs is good evidence, not a guarantee. If any recurs, log it here with its failure output | — | watch |
| F27 | An admin or owner may confirm a batch they created (a solo owner must be able to work); it is audited as `self_confirmed`. A stricter policy needs a second member | low | F30 |
| F27 | A restart fails a running batch: the running item becomes `failed`, queued items `skipped`; there is no resume | low | later |
| F27 | Batch items run one after another, each as its own FreeCAD process (about 1.3 s); no parallelism | low | later |
| F27 | Scratch documents `<tag>_s<N>` and staging copies are never purged | low | F30 |
| F27 | Web: no workflow definition editor beyond parameter values, no "Save as workflow" button in the chat (needs explicit replacements; API only), no schedule picker on a single run; batch progress is polled every 1.5 s, not streamed | medium | follow-up |
| F27 | No agent intent creates or runs workflows; workflows cannot change existing documents (F21 does) | low | later |
| F27 | `UNKNOWN_OPERATION` answers HTTP 404 (C2 table) for a bad workflow step; public error bodies carry no `details`, so a bad batch item cannot be named over HTTP | low | C2 revision |
| F27 | Batch create connects the adapter inside the request for the capability check; deferred jobs use a 5 s timer in one process; the macro includes no approval or validation; the MockAdapter leaves expectations unmeasured, so only FreeCAD proves geometry | low | later |
| F27 | `ruff format --check` reports 370 files that would be reformatted (342 before F27, so it grows with every feature); `ruff check` is clean. **Approved plan (2026-12-15):** a chore before F31, one isolated commit that only runs `ruff format .` (no logic changes), then add `ruff format --check .` as a permanent gate in the default commands and the Definition of done | medium | **Done 2026-12-16 in F31 (commit a77cdf3, 394 files, test selection identical at 1882 + 5); `ruff format --check` is now a gate in CLAUDE.md and `security.yml`** |
| Chore | Unexplained: a stray space appeared at the start of line 1 of `backend/app/services/agent_requests.py` during the chore (not from my edit; it broke 8 of the stress logs with `IndentationError`). I removed it. Same family as the F20 "repo incident"; cause unknown | low | watch; `git fsck` |

| F28 | Nothing was run against real Onshape. Unverified request details: rectangle line entities, `Top` and `Right` plane ids, `REMOVE` extrude, sketch coordinates in meters, mass-properties units, the element-list reply, the STEP export body, the `ERROR` feature status. Fixtures are hand-written (`tests/adapters/onshape_fake.py`), so a pass proves adapter logic only | high | first session with an Onshape account: `python -m pytest -m onshape`, then `python scripts/onshape_parity.py` |
| F28 | Onshape cannot add holes, fillets or chamfers (no request in the public docs), so the flagship plate stops at `add_hole`; no bounding box endpoint is documented (`unmeasured`); changing a document replays its steps into a new Onshape document (2,500 calls a year on free accounts); Onshape documents made by runs are never deleted | medium | when the docs or a live account show the requests |
| F28 | `GET /adapters` shows `onshape` as `available` when credentials exist, but nothing checks they work (`connect` sends no request) | low | first live session |
| Chore | **CONTRACTS.md corruption (2026-12-15/16).** Commit `d735b92` (F27) inflated `docs/plan/CONTRACTS.md` from 56 KB to 43 MB (one 765-character line inserted between every character: the signature of `str.replace("", x)`); found at the start of F28 and restored from `a94970c` in `d262e57`, keeping the one real edit, the C21 Substitution bullet. That bullet was then checked against `automation_engine/workflows/refs.py`, `check.py`, `build.py`, `models.py` and corrected to match (rounding to 9 decimals, unique ids, quantity keeps its unit). No other file showed the pattern (scan of all commits since 2026-12-14). Cause of the empty pattern not proven; probably not the same as the F20 zero-byte objects or the stray space. **Guards added:** `scripts/safe_replace.py` (refuses empty or non-unique old text and big growth) and `scripts/check_growth.py` (pre-commit hook in `.githooks/`, installed with `core.hooksPath`; limit 5,000 lines or 1 MiB growth per file, generated and binary files exempt; override `CADSTUDIO_ALLOW_GROWTH=<path>`). A fresh clone must run `python scripts/check_growth.py --install`. Small wrong edits are not caught by either | medium | watch; run `git fsck` and the growth check if anything odd appears |

| F29 | SOLIDWORKS adapter skipped for lack of a licensed Windows machine. To revive: set the feature back to NOT_STARTED, run `/start-feature F29` on Windows with SOLIDWORKS installed and automation permitted (outline spec still applies; it needs a detailed rewrite first) | low | when a licensed machine exists |

| F30 | Security review closed. Every residual risk is in `docs/plan/security/KNOWN_LIMITATIONS.md` (L-01 to L-22); rows above that name F30 as the planned fix are covered there by group (L-08, L-09, L-10, L-11, L-12, L-13, L-19 to L-22) and were not rewritten one by one. Highest: L-01 chromadb advisories without a fix, L-06 no real model run against hostile text, L-14 untested environments, L-15 CI coverage is partial | medium | F31 and later; re-run `pip-audit` on every dependency change |

| F31 | ~~High: F23 assembly validation passed on an unsolved assembly~~ **Fixed in F32** (`joint_faces_<id>`, ADR D-044): joints are checked against the faces asked for, and 1.0.x gets the reference form it solves. Not covered: rotation about the face normal; other 1.0.x/1.1.x builds; drawings on 1.0.0 (still gated) | — | done |
| F31 | Image uses Debian's FreeCAD 1.0.0 (not pinned, by decision); plate, bracket and assemblies (since F32) pass, drawings are refused. A FreeCAD 1.1.x in the image was offered and not chosen | low | when drawings are needed in a container |
| F31 | Slider joint leaves a free axis along the face normal, so a slider does not hold a part on a face (found by the example). Documented in the example and `KNOWN_LIMITATIONS.md`; not changed | low | joint vocabulary extension (F23 row) |
| F31 | Desktop package is the window only (639 MB, Linux, offscreen); no installer, signing or auto-update; not run on a clean machine, Windows or a real display; needs a running server | medium | a later feature that bundles the server, plus a Windows session |
| F31 | Container: `/app/output` (legacy hardcoded path) is not on the volume; knowledge search is not available (packages not in the image, embedder URL fixed to localhost); the Postgres password now comes from `.env` (`POSTGRES_PASSWORD=cadstudio` for the F11 integration test); the chat flagship was not run in a container (needs Ollama) | low | as needed |
| F31 | `tests/e2e/test_clean_install.py` (marker `integration`, needs Docker) is excluded from the default run by design; it passed through pytest on 2026-12-16 (1 passed, 13 s with a warm cache) and has a CI job `clean-install` in `.github/workflows/security.yml`, which passed in the first CI run (2026-12-16) | — | done |
| F31 | The user docs say "no marker-free `run` block exists": the docs commands test for those skips. Commands that need Docker or a server are `no-run` with a reason and are covered by the clean-install script only | low | none |
| Chore | ~~CI is red~~ **Fixed 2026-12-16** (`6c42cbd`, [run](https://github.com/NARWADENIK07/agentic-ai-cad-automation/actions/runs/49743899752), all three jobs passed). Cause: PySide6 needs 19 system libraries the runner lacked, so pytest stopped at collection (`libGL.so.1`, exit 2) and ran no test. Reproduced and fixed in a clean `ubuntu:24.04` container first; the `python` job is pinned to `ubuntu-24.04` | — | done |
| Chore | CI coverage is partial: no FreeCAD, `ollama`, `onshape`, Vitest or Playwright; 4 desktop parity tests skip (web app not built in the job); tests needing `pypdf`, `cv2`, `PIL`, `docx`, `chromadb` skip (not in `requirements-dev.txt`). `dependency-audit` and `clean-install` still use `ubuntu-latest` | medium | own chore |
| Audit 2026-12-17 | Drawing layout is third-angle for `standard: ISO` and the sheet states no projection method or symbol (`engineering/drawing_engine/plan.py`); an ISO reader assumes first-angle | medium | F33 |
| Audit 2026-12-17 | Flaky (sixth timing flake, bridge): `tests/bridge/test_hostile_bridge.py::test_a_file_over_the_limit_is_refused_before_any_byte_is_stored` failed 1 of 3 isolated runs on Python 3.13 (the `bridge_message_rejected` auth event can be written after the refusal reaches the client) | low | test-stability chore (BLUEPRINT §8.4) |
| Audit 2026-12-17 | `tests/bridge/test_network.py` (2 tests) read `/proc/<pid>/net/tcp6` and fail where IPv6 is disabled; no skip on Windows | low | CH-1 (Windows) or test-stability chore |

Full list with context: `docs/plan/AUDIT.md` §5.

## Milestones

| Milestone | Status | Verified on |
|---|---|---|
| M1 Vertical slice | reached | 2026-12-15 (flagship: MockAdapter `tests/agent/test_execution.py`, FreeCAD `tests/agent/test_flagship_freecad.py`) |
| M2 Platform | reached | 2026-12-15 (`tests/api/test_auth.py`: all routes need auth, cross-organization denial on every project route, roles, tokens, local mode) |
| M3 Web product | reached | 2026-12-15 (`apps/web/e2e/screens.spec.ts`: dashboard, projects, revisions with diff and rollback, jobs with cancel, audit, settings and viewer role against the real API; flagship chat from F16) |
| M4 Hybrid | reached | 2026-12-15 (`tests/desktop/test_flagship_desktop.py`: web UI in the shell on real FreeCAD through the same API and database as the browser; bridge end to end from F19 `tests/bridge/test_bridge_freecad.py`; shell + bridge together on one machine not run) |
| M5 Engineering intelligence | reached | 2026-12-15 (see the M5 demo script below; FreeCAD proofs `tests/api/test_workflows_freecad.py`, `tests/api/test_batches_freecad.py`; web `apps/web/e2e/automation.spec.ts`) |
| M6 Multi-CAD | reached on the Onshape half only, with a caveat | 2026-12-16: F29 SKIPPED (no licensed SOLIDWORKS), so Onshape alone is the M6 evidence, and it was proven against a **synthetic** server only (`tests/adapters/test_onshape*`, conformance 13); no live Onshape call has run. Treat M6 as not independently verified until `python -m pytest -m onshape` passes with an account |
| M7 Beta | reached, with caveats | 2026-12-16: tag `v0.1.0-beta.1`; evidence `docs/release/RELEASE_RUN_0.1.0-beta.1.md` and `CLEAN_INSTALL_REPORT.md`. Caveats: Linux only; FreeCAD 1.1.4 on the host and Debian 1.0.0 in the image (assemblies and drawings refused there); the plate runs as a workflow, the chat flagship was not run in a container (needs a model server); desktop package is the window only and was not run on a clean machine; no live Onshape, no SOLIDWORKS, CI passes (partial coverage, see Open issues), no external penetration test |

### M5 demo script (F27)

1. Save the flagship as a workflow: finish the flagship request in a chat, then `POST /projects/{id}/workflows` with `from_request_id`, the parameters and explicit `replacements` (the test helper `body_from_request` in `tests/api/workflows_support.py` shows the body). The Workflows page lists it. Proof: `tests/api/test_workflows_freecad.py`.
2. Run it with new dimensions: Workflows, open it, enter 150 x 90 x 12 and offset 12, Check plan, Run, Approve and run. On FreeCAD the independent inspection measures 150 x 90 x 12, four holes at (12,12) (138,12) (12,78) (138,78), all checks pass, and a run with the original values equals the flagship volume.
3. Run a 5-item batch with one bad item: Batches, New batch, paste a table, Create batch, a reviewer, admin or owner confirms by typing the item count. On FreeCAD (`tests/api/test_batches_freecad.py`) the item whose hole touches the plate edge fails with `GEOMETRY_VALIDATION_FAILED`, the others complete and keep revisions, the batch is `completed_with_errors`; cancelling mid-item kills the FreeCAD process (none left), keeps finished revisions (sha256 and size verified) and marks the rest `cancelled`.
4. Export the macro: workflow page, Download macro (or `POST .../macro`). FreeCAD, not the app, runs it; its volume equals the workflow run's within 1e-4.
