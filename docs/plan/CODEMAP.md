# CODEMAP — where things live

Kept current by `/finish-feature`. This is how a fresh session orients itself without re-exploring the repo. F00 fills it from the audit; every later feature adds its modules.

## Target repository structure

This is the shape the repo grows into across all 32 features — a reference, not something to build in one pass (see `DECISIONS.md` D-001: evolve the existing repo, add packages beside current code, migrate incrementally). When a feature creates a new top-level package, use the path shown here so every session agrees on names.

```text
agentic-ai-cad-automation/
├── apps/
│   ├── desktop/        # F20 — PySide6 shell
│   │   ├── main.py
│   │   ├── application/ windows/ panels/ widgets/ viewer/ bridge/ assets/
│   └── web/             # F15–F18 — React + TypeScript
│       ├── src/
│       │   ├── app/ components/ features/ hooks/ services/ stores/ types/
│       └── package.json
│
├── backend/
│   ├── app/             # existing + F12 extends under api/v1/, core/, auth/ (F14), database/, models/, repositories/, services/, websocket/ (F13)
│   └── workers/         # F13 — cad_worker.py, drawing_worker.py, task_worker.py
│
├── agent_core/          # F09–F10 — graph/ (workflow.py, state.py, nodes/), planning/, reasoning/, memory/, prompts/, recovery/, policies/
├── llm_gateway/         # F08 — providers/, routing/, schemas/, service.py
├── cad_ir/              # F06 — models/, feature_graph/, parameters/, units/, serialization/, translators/
│
├── cad_engine/          # existing — executor/, registry/, service/, document_manager/; F02–F05 extend operations/, schemas/, validators/, macros/
│
├── cad_adapters/        # F07 base/ (adapter.py, capabilities.py, registry.py); F07 freecad/; F28 onshape/; F29 solidworks/; inventor/ siemens_nx/ catia/ are later-target placeholders only
│
├── engineering/         # drawing_engine/ (F24), assembly_engine/ (F23), geometry_analysis/, engineering_rules/, validation/, conversion/ (F22), change_intelligence/ (F21)
├── knowledge_engine/    # F26 — loaders/, chunking/, embeddings/, vector_store/, retrieval/, rag_pipeline/
├── automation_engine/   # F27 — workflows/, templates/, executor/, scheduler/
├── storage/             # F05/F11 — file_manager/, revisions/, object_store/
│
├── configs/             # settings.yaml, cad_adapters.yaml, model_providers.yaml
├── migrations/          # F11 — Alembic
├── scripts/             # doctor.py (F00), setup_dev.py, smoke_test.py (existing, kept)
├── examples/            # F31 — mounting_plate/, mechanical_assembly/, drawing_to_cad/
│
├── tests/               # unit/ integration/ adapters/ agent/ api/ security/ end_to_end/
├── docs/plan/           # this plan (master plan, contracts, codemap, decisions, design system, features/)
│
├── .env.example  .gitignore  pyproject.toml  requirements.txt  docker-compose.yml  README.md
```

Packages not yet created show which feature creates them. Don't pre-create empty folders ahead of their feature — F00 rule 1 in `CLAUDE.md` ("one feature per session, no while-I'm-here work") applies to scaffolding too.

## Entry points

| What | Command or path |
|---|---|
| Unit tests | _see CLAUDE.md_ |
| Health check | `scripts/doctor.py` |
| API app | `backend/app/main.py` _(verify in F00)_ |
| Agent CLI | _added in F10_ |

## Packages and modules

| Path | Purpose | Public entry points | Added by | Tests |
|---|---|---|---|---|
| `cad_engine/executor/cad_executor.py` | Runs FreeCAD operations | _F00 fills_ | existing | |
| `cad_engine/registry/operation_registry.py` | Operation registry | | existing | |
| `cad_engine/registry/document_action_registry.py` | Document-level actions | | existing | |
| `cad_engine/service/cad_service.py` | Service boundary for CAD work | | existing | |
| `cad_engine/document_manager/manager.py` | Document lifecycle | | existing | |
| `backend/app/api.py` | Existing API endpoints | | existing | |

## Legacy paths and shims

| Old path/import | Replacement | Shim removed when |
|---|---|---|

## Config files

| File | Purpose |
|---|---|

## Test layout

| Folder | Contents | Marker |
|---|---|---|

## Fixtures and golden data

| Path | Used by |
|---|---|
