# PROGRESS — single source of truth

Updated only by `/checkpoint` and `/finish-feature`. If this file and a conversation disagree, this file wins.

## Current focus

- Feature: none started
- Next up: F00 — Repository baseline and audit

## Ledger

Status values: `NOT_STARTED` · `IN_PROGRESS` · `DONE` · `BLOCKED` · `SKIPPED`. A dependency is satisfied when it is DONE or SKIPPED.

| ID | Feature | Phase | Depends on | Spec | Status | Done on | Commit | Tests |
|---|---|---|---|---|---|---|---|---|
| F00 | [Repository baseline and audit](features/F00_baseline-audit.md) | 1 CAD core | — | detailed | NOT_STARTED | | | |
| F01 | [Core contracts: results, errors, units, IDs, logging](features/F01_core-contracts.md) | 1 CAD core | F00 | detailed | NOT_STARTED | | | |
| F02 | [Executor hardening, primitives and geometry validation](features/F02_executor-primitives.md) | 1 CAD core | F01 | detailed | NOT_STARTED | | | |
| F03 | [Sketches, pad, pocket and feature inspection](features/F03_sketch-pad-pocket.md) | 1 CAD core | F02 | detailed | NOT_STARTED | | | |
| F04 | [Holes, fillets, chamfers and parameter modification](features/F04_holes-fillets-modify.md) | 1 CAD core | F03 | detailed | NOT_STARTED | | | |
| F05 | [Staging, snapshots and revisions](features/F05_revisions-staging.md) | 1 CAD core | F02 | detailed | NOT_STARTED | | | |
| F06 | [CAD-IR v0.1 and translator](features/F06_cad-ir.md) | 1 CAD core | F04 | detailed | NOT_STARTED | | | |
| F07 | [Adapter layer, FreeCAD adapter, mock adapter, capabilities](features/F07_adapter-layer.md) | 1 CAD core | F05, F06 | detailed | NOT_STARTED | | | |
| F08 | [LLM gateway with Ollama and a fake provider](features/F08_llm-gateway.md) | 2 Agent | F01 | detailed | NOT_STARTED | | | |
| F09 | [Agent graph part 1: intent, requirements, clarification](features/F09_agent-requirements.md) | 2 Agent | F06, F08 | detailed | NOT_STARTED | | | |
| F10 | [Agent graph part 2: plan, approve, execute, validate, report (Milestone M1)](features/F10_agent-execution.md) **(M1)** | 2 Agent | F05, F07, F09 | detailed | NOT_STARTED | | | |
| F11 | [Persistence, repositories and audit log](features/F11_persistence.md) | 3 Platform | F10 | detailed | NOT_STARTED | | | |
| F12 | [Backend API v1](features/F12_api-v1.md) | 3 Platform | F11 | detailed | NOT_STARTED | | | |
| F13 | [Background jobs and live events](features/F13_jobs-events.md) | 3 Platform | F12 | detailed | NOT_STARTED | | | |
| F14 | [Authentication and authorization (Milestone M2)](features/F14_auth.md) **(M2)** | 3 Platform | F13 | detailed | NOT_STARTED | | | |
| F15 | [Web app shell and Claude-style design system](features/F15_web-shell.md) | 4 Interface | F14 | detailed | NOT_STARTED | | | |
| F16 | [Chat workspace: clarification, plan approval, tool steps](features/F16_chat-workspace.md) | 4 Interface | F15, F13 | detailed | NOT_STARTED | | | |
| F17 | [Artifact panel and 3D viewer](features/F17_artifact-viewer.md) | 4 Interface | F16 | detailed | NOT_STARTED | | | |
| F18 | [Project, document, revision, job and settings screens (Milestone M3)](features/F18_project-screens.md) **(M3)** | 4 Interface | F17 | outline | NOT_STARTED | | | |
| F19 | [Local CAD bridge](features/F19_local-bridge.md) | 4 Interface | F14, F13 | outline | NOT_STARTED | | | |
| F20 | [Desktop shell (Milestone M4)](features/F20_desktop-shell.md) **(M4)** | 4 Interface | F19, F18 | outline | NOT_STARTED | | | |
| F21 | [Parameter change and impact analysis](features/F21_change-impact.md) | 5 Engineering intelligence | F04, F11, F13 | outline | NOT_STARTED | | | |
| F22 | [STEP/IGES import and export, honest conversion](features/F22_step-conversion.md) | 5 Engineering intelligence | F07 | outline | NOT_STARTED | | | |
| F23 | [Assembly intelligence](features/F23_assemblies.md) | 5 Engineering intelligence | F07, F10 | outline | NOT_STARTED | | | |
| F24 | [CAD-to-drawing](features/F24_cad-to-drawing.md) | 5 Engineering intelligence | F07 | outline | NOT_STARTED | | | |
| F25 | [Drawing-to-CAD with confirmation](features/F25_drawing-to-cad.md) | 5 Engineering intelligence | F24, F10 | outline | NOT_STARTED | | | |
| F26 | [Engineering knowledge (RAG) and rule packs](features/F26_knowledge-rag.md) | 5 Engineering intelligence | F11, F10 | outline | NOT_STARTED | | | |
| F27 | [Automation studio and background batches (Milestone M5)](features/F27_automation-studio.md) **(M5)** | 5 Engineering intelligence | F13, F10 | outline | NOT_STARTED | | | |
| F28 | [Onshape adapter](features/F28_onshape-adapter.md) | 6 Multi-CAD | F07, F10 | outline | NOT_STARTED | | | |
| F29 | [SOLIDWORKS adapter prototype (Milestone M6)](features/F29_solidworks-adapter.md) **(M6)** | 6 Multi-CAD | F07, F28 | outline | NOT_STARTED | | | |
| F30 | [Security review and hardening](features/F30_security-hardening.md) | 7 Release | F27, F20 | outline | NOT_STARTED | | | |
| F31 | [Packaging, documentation and beta (Milestone M7)](features/F31_beta-release.md) **(M7)** | 7 Release | F30 | outline | NOT_STARTED | | | |

## Work in progress

Written by `/checkpoint`, cleared by `/finish-feature`.

_(none)_

## Environment facts

Filled by F00. Correct them whenever they change. Nothing below is verified yet.

- OS: _unknown_
- App Python (venv): _unknown_ — an earlier session reported 3.14.x; F00 must confirm it can install FastAPI, Pydantic v2, SQLAlchemy, Alembic, LangGraph and PySide6
- FreeCAD executable: _unknown_ — an earlier session reported `C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe`
- FreeCAD version / bundled Python: _unknown_ — an earlier session reported Python 3.11.x
- Git: _unknown_
- Baseline test result: _unknown_
- Unit test command: _see CLAUDE.md_

## Contract changes log

| Date | Contract | Change | ADR | Features affected |
|---|---|---|---|---|

## Open issues and tech debt

| Found in | Issue | Severity | Planned fix |
|---|---|---|---|

## Milestones

| Milestone | Status | Verified on |
|---|---|---|
| M1 Vertical slice | not reached | |
| M2 Platform | not reached | |
| M3 Web product | not reached | |
| M4 Hybrid | not reached | |
| M5 Engineering intelligence | not reached | |
| M6 Multi-CAD | not reached | |
| M7 Beta | not reached | |
