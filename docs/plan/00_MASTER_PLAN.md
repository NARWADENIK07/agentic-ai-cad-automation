# Agentic CAD Studio — Master Plan

**Decided direction:** full scope · multi-CAD · hybrid desktop + web · goal: improve on existing AI-CAD copilots · startup-ready.
**Foundation:** the existing `agentic-ai-cad-automation` repository (FreeCAD executor, registries, CAD service, document manager, FastAPI, tests). We evolve it. We do not restart it.
**v2 direction (proposed 2026-12-17, ADR D-045):** a MecAgent-inspired extension, features F33–F56 and milestones M8–M14. Entry point: [`BLUEPRINT.md`](BLUEPRINT.md).

## 1. What we are building

An engineer describes a part or a change in plain language. The system extracts requirements, asks about anything critical that is missing, builds a CAD-neutral design representation (CAD-IR), shows a reviewable plan, waits for approval, executes registered operations through a CAD adapter, validates the result independently, and saves a new revision with a full audit trail.

It is not:

- a chatbot that writes CAD scripts and hopes they run;
- a mesh generator (outputs must be editable native CAD features where the CAD system supports them);
- a certifier. Geometric validity is not engineering safety, compliance or manufacturability, and the product never claims it is.

## 2. The idea in one picture

```
 Request ──► Requirements ──► Clarify? ──► CAD-IR ──► Plan ──► Approve
                                  ▲                                │
                                  └──── user answers               ▼
 Report ◄── Save revision ◄── Validate ◄── Inspect ◄── Execute (staged copy)
                                  │                         │
                                  └──► Recover (bounded) ◄──┘
                         Adapter: FreeCAD → Onshape → SolidWorks → …
```

The language model interprets intent and proposes structure. Deterministic code plans, executes and validates. The model is never trusted for geometric correctness.

## 3. Decision baseline

Change any of these only through an ADR in `DECISIONS.md`.

| Area | Decision |
|---|---|
| Strategy | Evolve existing repo; modular monolith; add packages beside existing code |
| First CAD | FreeCAD (separate runtime, JSON file protocol) |
| Second / third CAD | Onshape (cloud API), then SolidWorks (Windows, licensed) |
| Design representation | CAD-IR, versioned, adapter-neutral |
| Agent | LangGraph state machine, typed state, bounded retries, approval gates |
| LLM | Provider interface; Ollama first; cloud providers behind the same interface. Proposed (D-045): real cloud providers with per-project consent and budgets in F36 |
| Backend | FastAPI, Pydantic v2 contracts, `/api/v1` |
| Data | SQLAlchemy + Alembic; SQLite for dev/tests, PostgreSQL for deployment |
| Queue | Behind a `JobQueue` interface; in-process over the database (D-024). Proposed (D-045): PostgreSQL-backed worker processes for server deployments in F55; no Redis/Celery |
| Knowledge | Chroma as an optional extra, Ollama `nomic-embed-text` default embedder or offline hashing (D-037; BGE-M3 was not adopted). pgvector to evaluate for servers (F55) |
| Web UI | React + TypeScript, Claude-style design system (`DESIGN_SYSTEM.md`) |
| Desktop | PySide6 shell hosting the same web UI (confirmed, D-031); Windows installer in F51 |
| Tests | pytest with markers; Playwright for UI; deterministic CAD tests decide correctness |

## 4. Architecture rules

1. The agent never imports a vendor CAD library. Only adapters do.
2. LLM output is data. It passes schema validation, capability checks and policy checks before anything runs.
3. Operations come from an allowlisted registry with typed parameters. No generated code is executed.
4. CAD runs in an isolated process with a timeout. A crash never takes down the API.
5. Source documents are immutable. Work happens on staged copies; promotion to a revision is explicit.
6. Every plan, approval, operation and validation is recorded.
7. Untrusted content (uploads, PDFs, CAD metadata, retrieved text) is data, never instructions.
8. UI talks to the API only. The API talks to services. Services talk to adapters.

## 5. How we build: one feature per session

Each feature has its own spec in `features/`. A spec is self-contained: goal, files to read, what to build, tests, definition of done, handoff. State lives in files, so the conversation can be wiped at any time.

```
/start-feature  →  build  →  /finish-feature  →  /clear  →  /start-feature …
```

`/checkpoint` is the mid-feature escape hatch. See `WORKFLOW.md`.

Specs for F00–F17 are detailed. Later specs are outlines on purpose: they get rewritten against the real code by `/start-feature` and need your go-ahead before building. That keeps them honest.

## 6. Roadmap

Sequence is fixed by dependencies. There are no calendar dates here: a feature takes one to three sessions, and the earlier 28-week figure remains a planning estimate for a serious beta.

| Milestone | After | What is true when it is reached |
|---|---|---|
| M1 Vertical slice | F10 | The flagship request runs end to end from a CLI against FreeCAD |
| M2 Platform | F14 | API, persistence, jobs and auth work; cross-project access is denied |
| M3 Web product | F18 | The Claude-style web workspace runs the full flow |
| M4 Hybrid | F20 | Desktop shell and local bridge share projects with the web app |
| M5 Engineering intelligence | F27 | Change impact, STEP, assemblies, drawings, knowledge, automations |
| M6 Multi-CAD | F29 | Onshape works; SolidWorks prototype works if a licensed machine is available |
| M7 Beta | F31 | Hardened, packaged, documented |
| M8 Drawing and knowledge workspace | F35 | Drawings, drawing intake and knowledge are reachable from the web app and proven on Windows (proposed, D-045) |
| M9 General modelling | F40 | Prismatic and turned parts from text, measured on real models, invented-value rate 0 (proposed) |
| M10 Reverse engineering | F42 | STEP, drawings and sketches become parametric parts with equivalence proofs (proposed) |
| M11 Assemblies and product data | F47 | Assemblies with materials, BOMs, exploded views and assembly drawings (proposed) |
| M12 Change and automation | F50 | Revision comparison, change management v2, AI-authored automations (proposed) |
| M13 Live agent and desktop | F52 | Windows installer and the live FreeCAD copilot (proposed) |
| M14 Team and production | F56 | Collaboration, durable workers, backups and observability (proposed) |

### Feature index

| ID | Feature | Phase | Depends on | Spec |
|---|---|---|---|---|
| F00 | [Repository baseline and audit](features/F00_baseline-audit.md) | 1 CAD core | — | detailed |
| F01 | [Core contracts: results, errors, units, IDs, logging](features/F01_core-contracts.md) | 1 CAD core | F00 | detailed |
| F02 | [Executor hardening, primitives and geometry validation](features/F02_executor-primitives.md) | 1 CAD core | F01 | detailed |
| F03 | [Sketches, pad, pocket and feature inspection](features/F03_sketch-pad-pocket.md) | 1 CAD core | F02 | detailed |
| F04 | [Holes, fillets, chamfers and parameter modification](features/F04_holes-fillets-modify.md) | 1 CAD core | F03 | detailed |
| F05 | [Staging, snapshots and revisions](features/F05_revisions-staging.md) | 1 CAD core | F02 | detailed |
| F06 | [CAD-IR v0.1 and translator](features/F06_cad-ir.md) | 1 CAD core | F04 | detailed |
| F07 | [Adapter layer, FreeCAD adapter, mock adapter, capabilities](features/F07_adapter-layer.md) | 1 CAD core | F05, F06 | detailed |
| F08 | [LLM gateway with Ollama and a fake provider](features/F08_llm-gateway.md) | 2 Agent | F01 | detailed |
| F09 | [Agent graph part 1: intent, requirements, clarification](features/F09_agent-requirements.md) | 2 Agent | F06, F08 | detailed |
| F10 | [Agent graph part 2: plan, approve, execute, validate, report (Milestone M1)](features/F10_agent-execution.md) **(M1)** | 2 Agent | F05, F07, F09 | detailed |
| F11 | [Persistence, repositories and audit log](features/F11_persistence.md) | 3 Platform | F10 | detailed |
| F12 | [Backend API v1](features/F12_api-v1.md) | 3 Platform | F11 | detailed |
| F13 | [Background jobs and live events](features/F13_jobs-events.md) | 3 Platform | F12 | detailed |
| F14 | [Authentication and authorization (Milestone M2)](features/F14_auth.md) **(M2)** | 3 Platform | F13 | detailed |
| F15 | [Web app shell and Claude-style design system](features/F15_web-shell.md) | 4 Interface | F14 | detailed |
| F16 | [Chat workspace: clarification, plan approval, tool steps](features/F16_chat-workspace.md) | 4 Interface | F15, F13 | detailed |
| F17 | [Artifact panel and 3D viewer](features/F17_artifact-viewer.md) | 4 Interface | F16 | detailed |
| F18 | [Project, document, revision, job and settings screens (Milestone M3)](features/F18_project-screens.md) **(M3)** | 4 Interface | F17 | outline |
| F19 | [Local CAD bridge](features/F19_local-bridge.md) | 4 Interface | F14, F13 | outline |
| F20 | [Desktop shell (Milestone M4)](features/F20_desktop-shell.md) **(M4)** | 4 Interface | F19, F18 | outline |
| F21 | [Parameter change and impact analysis](features/F21_change-impact.md) | 5 Engineering intelligence | F04, F11, F13 | outline |
| F22 | [STEP/IGES import and export, honest conversion](features/F22_step-conversion.md) | 5 Engineering intelligence | F07 | outline |
| F23 | [Assembly intelligence](features/F23_assemblies.md) | 5 Engineering intelligence | F07, F10 | outline |
| F24 | [CAD-to-drawing](features/F24_cad-to-drawing.md) | 5 Engineering intelligence | F07 | outline |
| F25 | [Drawing-to-CAD with confirmation](features/F25_drawing-to-cad.md) | 5 Engineering intelligence | F24, F10 | outline |
| F26 | [Engineering knowledge (RAG) and rule packs](features/F26_knowledge-rag.md) | 5 Engineering intelligence | F11, F10 | outline |
| F27 | [Automation studio and background batches (Milestone M5)](features/F27_automation-studio.md) **(M5)** | 5 Engineering intelligence | F13, F10 | outline |
| F28 | [Onshape adapter](features/F28_onshape-adapter.md) | 6 Multi-CAD | F07, F10 | outline |
| F29 | [SOLIDWORKS adapter prototype (Milestone M6)](features/F29_solidworks-adapter.md) **(M6)** | 6 Multi-CAD | F07, F28 | outline |
| F30 | [Security review and hardening](features/F30_security-hardening.md) | 7 Release | F27, F20 | outline |
| F31 | [Packaging, documentation and beta (Milestone M7)](features/F31_beta-release.md) **(M7)** | 7 Release | F30 | outline |
| F32 | [Assembly validation that cannot pass an unsolved assembly](features/F32_assembly-validation.md) | 7 Release | F23, F31 | detailed |
| F33 | [CAD-to-Drawing workspace](features/F33_drawing-workspace.md) | 8 Product surface | F24, F18, F13 | detailed |
| F34 | [Drawing-to-CAD workspace](features/F34_drawing-intake-workspace.md) | 8 Product surface | F25, F18, F16 | outline |
| F35 | [Engineering knowledge workspace and cited answers](features/F35_knowledge-workspace.md) | 8 Product surface | F26, F16, F18 | outline |
| F36 | [LLM providers, budgets and evaluation harness](features/F36_llm-providers-evaluation.md) | 9 General modeling | F08, F09, F10 | detailed |
| F37 | [Runtime v2: modular FreeCAD runtime and batched execution](features/F37_runtime-v2.md) | 9 General modeling | F07, F13 | outline |
| F38 | [Modeling vocabulary v2 and CAD-IR 0.3](features/F38_modeling-vocabulary-v2.md) | 9 General modeling | F37, F06, F04 | outline |
| F39 | [Text-to-CAD v2: model-proposed feature graphs](features/F39_text-to-cad-v2.md) | 9 General modeling | F36, F38 | detailed (started 2026-12-31, step 0) |
| F40 | [Natural-language modification v2](features/F40_nl-modification-v2.md) | 9 General modeling | F39, F21 | outline |
| F41 | [STEP-to-CAD v2: feature reconstruction](features/F41_step-reconstruction.md) | 10 Reverse engineering | F22, F38, F39 | outline |
| F42 | [Drawing-to-CAD v2 and Sketch-to-CAD](features/F42_drawing-sketch-to-cad-v2.md) | 10 Reverse engineering | F34, F39, F36 | outline |
| F43 | [Assembly workspace](features/F43_assembly-workspace.md) | 11 Assemblies and product data | F32, F23, F18 | outline |
| F44 | [Materials and mass properties](features/F44_materials.md) | 11 Assemblies and product data | F07, F18 | outline |
| F45 | [Parameters, equations and tolerances](features/F45_parameters-equations.md) | 11 Assemblies and product data | F38, F40 | outline |
| F46 | [Bill of materials and exploded views](features/F46_bom-exploded-views.md) | 11 Assemblies and product data | F43, F44 | outline |
| F47 | [Assembly modification and assembly drawings](features/F47_assembly-change-drawings.md) | 11 Assemblies and product data | F43, F46, F33, F45 | outline |
| F48 | [Revision comparison v2](features/F48_revision-comparison-v2.md) | 12 Change and automation | F39, F33, F17 | outline |
| F49 | [Engineering change management v2](features/F49_change-management-v2.md) | 12 Change and automation | F48, F43, F33, F21 | outline |
| F50 | [AI-authored automations](features/F50_ai-automations.md) | 12 Change and automation | F27, F39 | outline |
| F51 | [Desktop app v2: Windows installer and bundled local server](features/F51_desktop-v2.md) | 13 Live agent and desktop | F20, F31 | outline |
| F52 | [Live CAD Agent for FreeCAD](features/F52_live-cad-agent.md) | 13 Live agent and desktop | F51, F19, F39, F40 | outline |
| F53 | [Multi-CAD verification: live Onshape](features/F53_multicad-verification.md) | 13 Live agent and desktop | F28 | outline |
| F54 | [Team collaboration](features/F54_team-collaboration.md) | 14 Team and production | F14, F18 | outline |
| F55 | [Production platform: durable workers, storage and shared limits](features/F55_production-platform.md) | 14 Team and production | F13, F11 | outline |
| F56 | [Observability, operations and hardening v2](features/F56_observability-hardening-v2.md) | 14 Team and production | F55, F30 | outline |
| F57 | [Live view: approved plans drawn in an open FreeCAD window](features/F57_live-view-freecad.md) | 13 Live agent and desktop | F07, F10, F16 | detailed |
| F58 | [MCP server: assistants propose, a person approves](features/F58_mcp-server.md) | 13 Live agent and desktop | F12, F14, F16, F57 | detailed |
| F59 | [User interface: simpler screens in plain words](features/F59_user-interface.md) | 4 Interface | F15, F16, F17, F18, F20, F27, F33, F34, F35, F36, F57, F58 | detailed |

## 7. The flagship test

Used from M1 onward and re-run for every adapter.

> Request: "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges."

1. The agent asks for the missing edge offset. It does not invent one.
2. The user answers "10 mm from each edge, measured from the plate's lower-left corner."
3. The plan shows: constrained rectangle sketch, 10 mm pad, four Ø8 holes at (10,10), (110,10), (10,70), (110,70). Parameters show their source (user-specified).
4. The user approves. FreeCAD builds it on a staged copy.
5. Validation measures the bounding box 120 × 80 × 10 mm, four holes of Ø8 at the stated centers, a valid single solid, within tolerance.
6. A new revision is saved as native `.FCStd`, STEP is exported where supported, and the audit trail is stored.
7. Later milestones show the same result in the web and desktop viewers, and compare it with the Onshape result.

## 8. Risks and how the plan handles them

| Risk | Handling |
|---|---|
| App Python and FreeCAD Python differ | Process boundary + JSON protocol; versions recorded in F00 |
| Newest Python lacks wheels for planned libraries | F00 checks installability and raises an ADR before anything depends on it |
| LLM invents dimensions | Unknown stays unknown; deterministic requirement rules force clarification |
| Edge/face names change after edits (FreeCAD topological naming) | F04 selects geometry by criteria, never by names like `Edge7` |
| Exit code 0 but wrong geometry | Independent validator is the only source of "success" |
| Over-abstracting multi-CAD | Capability negotiation, parity labels, conformance tests with real adapters |
| Scope growth | One feature per session; out-of-scope items go to Open issues |
| Context loss between sessions | All state in `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, `DECISIONS.md` |

## 9. Not promised

Regulatory compliance, certification, safety sign-off, guaranteed manufacturability, feature-history recovery from STEP, identical features across CAD systems, or any commercial CAD adapter without a licensed test environment.

## 10. Open questions (defaults in use)

| Question | Default until decided |
|---|---|
| Who is the first user group? | Individual engineers and students on one Windows machine |
| Does the desktop app embed FreeCAD or drive a separate process? | Separate process |
| Do web users reach local CAD through the desktop bridge or a remote worker? | Desktop bridge first |
| Auth provider | Vetted library with local accounts; SSO later |
| Is PostgreSQL needed for the first single-user release? | No; SQLite until F11 says otherwise |
| LLM hardware and latency targets | Measure in F09 with Ollama and record |
| Commercial CAD licences for Onshape / SolidWorks | Needed before F28 / F29; F29 may be SKIPPED |
| v2 open decisions (licence, cloud models, container FreeCAD, first user group, …) | See `BLUEPRINT.md` §4 and §9.3 |
