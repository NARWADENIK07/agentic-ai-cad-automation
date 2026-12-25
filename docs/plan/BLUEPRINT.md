# Agentic CAD Studio — v2 blueprint (MecAgent-inspired)

| | |
|---|---|
| Status | **Proposed, for review** (ADR D-045, status Proposed) |
| Date | 2026-12-17 |
| Baseline | `main` at `e0164aa` (F32 closed afterwards at `8587e4b`, tag `F32-done`), beta `0.1.0-beta.1` |
| Scope | Planning only. No application code, test or configuration was changed. |

## 0. How to read this

This blueprint **extends** the existing plan; it does not replace it. `00_MASTER_PLAN.md`, `PROGRESS.md`, `CONTRACTS.md`, `DECISIONS.md`, `CODEMAP.md` and the `/start-feature` → `/finish-feature` loop stay exactly as they are. The blueprint adds a researched product direction, an audit, architecture documents, and 24 new features (F33–F56) in the existing format, numbered after F32.

**Naming.** The Stage 1 brief asked for `F01_CAD_TO_DRAWING.md`. F01–F32 already exist (F01 is core contracts; CAD-to-drawing is F24, done at engine level). So CAD-to-Drawing as a product workflow is **F33**, building on F24. No existing file was renamed.

## 1. Readiness assessment (deliverable P)

| Area | Ready? | Evidence | Blocking for F33? |
|---|---|---|---|
| Codebase foundation | **Yes** | 177 commits, contracts v1.15, 45 ADRs, lint and format clean | No |
| Test suite | **Yes, with flakes** | My run: 1,703 passed, 27 skipped, 3 failed (1 timing flake, 2 sandbox-only IPv6) | No; stability chore recommended |
| Drawing engine (F24) | **Yes to extend** | Views, dimensions, three-way checks, SVG/PDF writers | No |
| Windows | **No** | Never run on Windows although it is the stated development machine. **Deferred and unverified**: no Windows machine is available now | Linux baseline done (CH-1L, 2026-12-22); Windows deferred |
| Real language model | **No** | Golden pass rate never measured | No for F33; yes for F39 |
| Specifications | **F33 detailed; F34–F56 outlines** | Outlines become detailed at `/start-feature` (existing workflow) | No |
| Decisions | **Pending your approval** | Section 4 | Items 1–4 |
| Licence | **No** | No `LICENSE` file | No for F33; yes before F51 |

**Verdict:** ready to begin CAD-to-Drawing (F33) as soon as you approve section 4 items 1–4 and chore CH-1L has recorded the Linux FreeCAD 1.1.x baseline (done 2026-12-22). Windows is deferred and unverified.

## 2. Document map (deliverables A–P)

| Deliverable | File |
|---|---|
| A Reference product analysis | `REFERENCE_ANALYSIS.md` |
| B Repository audit | `AUDIT_2026-12-17.md` |
| C System architecture | `ARCHITECTURE.md` §1–3 |
| D Technology stack decisions | `ARCHITECTURE.md` §4 |
| E Database architecture and ER diagrams | `DATABASE_DESIGN.md` |
| F API specification | `API_SPECIFICATION.md` |
| G CAD engine architecture | `CAD_ENGINE_ARCHITECTURE.md` |
| H AI agent architecture | `AI_AGENT_ARCHITECTURE.md` |
| I Security architecture | `security/SECURITY_ARCHITECTURE.md` |
| J Testing strategy | `TESTING_STRATEGY.md` |
| K Deployment architecture | `ARCHITECTURE.md` §5 |
| L Dependency-aware roadmap | §5 below, `00_MASTER_PLAN.md` §6 (amended), `features/F33`–`F56` |
| M Detailed CAD-to-Drawing spec | `features/F33_drawing-workspace.md` |
| N Session-by-session strategy | §8 below |
| O Risks, assumptions, unresolved decisions | §9 below |
| P Readiness assessment | §1 above |

### 2.1 Requested documentation structure, adapted (no duplicates)

| Requested | Where it lives | Why not a new file |
|---|---|---|
| `PRODUCT_VISION.md` | `00_MASTER_PLAN.md` §1 + this file §6 + `REFERENCE_ANALYSIS.md` §7 | The master plan already holds the vision |
| `PRODUCT_REQUIREMENTS.md` | Functional and non-functional requirements in each feature spec | Requirements belong next to their feature |
| `FEATURE_MATRIX.md` | `REFERENCE_ANALYSIS.md` §4 (product) and `docs/CAPABILITY_MATRIX.md` (per adapter, generated) | Two different matrices already have homes |
| `ARCHITECTURE.md`, `TECH_STACK.md`, `DEPLOYMENT_ARCHITECTURE.md` | `ARCHITECTURE.md` (one file, three parts) | They describe one system |
| `DATABASE_DESIGN.md`, `API_SPECIFICATION.md`, `CAD_ENGINE_ARCHITECTURE.md`, `AI_AGENT_ARCHITECTURE.md`, `TESTING_STRATEGY.md` | New files in `docs/plan/` | Did not exist |
| `SECURITY_ARCHITECTURE.md` | `docs/plan/security/` beside the threat model | Keeps security together |
| `ROADMAP.md` | `00_MASTER_PLAN.md` §6 (amended) | The feature index already exists there |
| `PROJECT_STATUS.md`, `FEATURE_ACCEPTANCE.md`, `SESSION_LOG.md` | `PROGRESS.md` (ledger with evidence), feature §6–7, git log and tags | Already maintained by the commands |
| `ADR/` folder | `DECISIONS.md` (single file, D-001–D-045) | The commands append there |
| `docs/features/F01_…` | `docs/plan/features/F33_…` onward | `/start-feature` reads this folder |

## 3. Key findings

1. **The engine is ahead of the product.** Assemblies and CAD-to-drawing output have no API and no user interface. Drawing intake and knowledge have an API but no user interface. STEP import has an API (`format=step`) but no user interface. Surfacing them is the cheapest value and is Phase 8.
2. **Windows has never been run**, and nothing in the evidence covers the platform you develop on. This must come first.
3. **Model quality is unmeasured.** Before widening Text-to-CAD, measure (F36).
4. **One defect found in the drawing engine**: the sheet uses third-angle arrangement for ISO and shows no projection symbol (K-2). F33 fixes it; Indian practice (IS/SP 46) uses first-angle.
5. **MecAgent's lead** is breadth of modelling in commercial CAD, drawing richness (GD&T), the live in-CAD mode and Windows distribution. **Our lead** is independent validation, no executed model code, local-first privacy, revisions and audit. The roadmap keeps the lead while closing the gaps in a technically sound order.

## 4. Decisions that need your approval

| # | Decision | Recommendation | Why |
|---|---|---|---|
| 1 | Adopt the v2 roadmap F33–F56 and milestones M8–M14 as an amendment to the master plan | **Approve** | Records the direction in files (ADR D-045) |
| 2 | Run chore CH-1L (Linux baseline with FreeCAD 1.1.x) before F33 | **Approve** | Done 2026-12-22. F33 depends on TechDraw behaviour that is unverified on Windows (deferred) |
| 3 | Keep F-numbering: CAD-to-Drawing is F33, not F01 | **Approve** | Avoids collisions with F01–F32 and broken links |
| 4 | ISO drawings offer first-angle (preselected) and third-angle; ASME third-angle only; the projection is always stated on the sheet | **Approve** | Correctness for ISO readers |
| 5 | F32 (assembly validation) is closed (`8587e4b`, tag `F32-done`). It was a prerequisite for F43, now satisfied | None (done) | Independent of F33 |
| 6 | Allow cloud model providers with per-project opt-in, text only by default (F36) | Approve, or keep local-only | Frontier models are likely needed for general Text-to-CAD; privacy kept by consent |
| 7 | No Redis or Celery; PostgreSQL-backed workers for server deployments (F55) | Approve | Celery and Redis have no official Windows support; PostgreSQL is already required for servers |
| 8 | Live CAD Agent may modify the open document inside an undoable transaction (amends rule 7 for live mode only, ADR in F52) | Approve direction now, details in F52 | MecAgent's core experience needs it |
| 9 | Choose a licence before any installer is distributed (F51) | Your choice (MIT, Apache-2.0, AGPL-3.0, proprietary) | Legal precondition; affects contributions and competitors |
| 10 | Container image FreeCAD: switch from Debian 1.0.0 to a pinned 1.1.x so drawings work in Docker | Approve when the server matters (revisits D-042) | Today the shipped image refuses drawings; assemblies run on 1.0 since F32 |
| 11 | Mark `agentic-ai-cad-automation-docs` as superseded | Approve | It contradicts the current plan |
| 12 | First user group stays "individual engineers on one Windows machine" (keeps team and production work in M14) | Approve, or say if a team server is needed sooner | Decides whether M14 moves before M11 |

## 5. Roadmap (deliverable L)

### 5.1 Milestones

| Milestone | Features | What is true when reached |
|---|---|---|
| (gate) | CH-1L Linux baseline (done); Windows deferred; test-stability chore | Linux facts recorded; known flakes fixed or quarantined |
| (done) | F32 Assembly validation, closed in `8587e4b` (tag `F32-done`) | Assemblies cannot pass unsolved |
| **M8 Drawing and knowledge workspace** | F33 CAD-to-Drawing, F34 Drawing-to-CAD workspace, F35 Knowledge workspace | Users reach drawings, intake and knowledge from the web app, proven on Windows |
| **M9 General modelling** | F36 LLM providers and eval, F37 Runtime v2, F38 Modelling vocabulary v2, F39 Text-to-CAD v2, F40 Modification v2 | Arbitrary prismatic and turned parts from text, measured on real models, invented-value rate 0 |
| **M10 Reverse engineering** | F41 STEP reconstruction, F42 Drawing and sketch to CAD v2 | STEP, drawings and sketches become parametric parts with equivalence proofs |
| **M11 Assemblies and product data** | F43 Assembly workspace, F44 Materials, F45 Parameters and equations, F46 BOM and exploded views, F47 Assembly change and drawings | Assemblies with materials, BOMs, exploded and assembly drawings |
| **M12 Change and automation** | F48 Revision comparison, F49 Change management v2, F50 AI-authored automations | Full change control and saved automations |
| **M13 Live agent and desktop** | F51 Desktop v2 (Windows installer), F52 Live CAD Agent, F53 Multi-CAD verification (blocked on an account) | In-FreeCAD live copilot on an installed Windows app |
| **M14 Team and production** | F54 Collaboration, F55 Production platform, F56 Observability and hardening v2 | Self-hosted team server with workers, backups and metrics |

**Amended 2026-12-25 (ADR D-068):** F57 (live view, new documents only) and F58 (MCP server) are added to M13 and built before F34, with F36 session 1 between them. See [`LIVE_DEMO_PLAN.md`](LIVE_DEMO_PLAN.md).

### 5.2 Dependency graph

```mermaid
flowchart LR
  CH1[CH-1L Linux baseline, done] --> F33
  F24((F24)) --> F33[F33 Drawing workspace]
  F25((F25)) --> F34[F34 Intake workspace]
  F26((F26)) --> F35[F35 Knowledge]
  F08((F08-F10)) --> F36[F36 LLM + eval]
  F07((F07)) --> F37[F37 Runtime v2]
  F37 --> F38[F38 Vocabulary v2]
  F36 --> F39[F39 Text-to-CAD v2]
  F38 --> F39
  F39 --> F40[F40 Modification v2]
  F21((F21)) --> F40
  F22((F22)) --> F41[F41 STEP reconstruction]
  F38 --> F41
  F39 --> F41
  F34 --> F42[F42 Drawing/sketch v2]
  F39 --> F42
  F36 --> F42
  F32[F32 Assembly validation] --> F43[F43 Assembly workspace]
  F43 --> F46[F46 BOM + exploded]
  F44[F44 Materials] --> F46
  F38 --> F45[F45 Parameters]
  F40 --> F45
  F43 --> F47[F47 Assembly change + drawings]
  F46 --> F47
  F33 --> F47
  F45 --> F47
  F39 --> F48[F48 Comparison v2]
  F33 --> F48
  F48 --> F49[F49 ECM v2]
  F43 --> F49
  F27((F27)) --> F50[F50 AI automations]
  F39 --> F50
  F20((F20)) --> F51[F51 Desktop v2]
  F51 --> F52[F52 Live CAD Agent]
  F39 --> F52
  F40 --> F52
  F28((F28)) --> F53[F53 Onshape live]
  F14((F14)) --> F54[F54 Collaboration]
  F13((F13)) --> F55[F55 Production platform]
  F55 --> F56[F56 Observability + hardening]
```

### 5.3 Why this order and not MecAgent's

- **Verify before building on it.** CH-1L (Linux, done) and F36 (real models) produce facts that later features depend on; building first and measuring later would repeat the F09/F10 situation.
- **Surface before widen.** F33–F35 turn existing engines into product value at low risk and exercise the stack end to end on Windows.
- **Foundation before vocabulary, vocabulary before intelligence.** F37 (runtime split and batching) makes F38's dozen new operations cheap and fast; F38 gives F39 something to plan with; F39 stores the design intent that F40, F41, F45, F48 need.
- **Correctness before assemblies.** F32 made assembly validation trustworthy (closed, tag `F32-done`) before F43 exposes assemblies to users.
- **Live agent late on purpose.** The live mode multiplies the impact of every agent mistake (it edits the user's open file), so it comes after the agent is measured and the modification path is proven (F39, F40), and after the Windows desktop app exists to pair with (F51).
- **Team and production last** while the first user is a single engineer (decision 12). If that changes, M14 moves before M11 with no dependency conflict.

## 6. Vision coverage (the 24 capabilities)

| # | Capability | Feature(s) |
|---|---|---|
| 1 | CAD-to-Drawing | F33 (+F47) |
| 2 | Drawing-to-CAD | API exists (F25); web workspace F34, F42 |
| 3 | Text-to-CAD | F36, F37, F38, F39 |
| 4 | STEP-to-CAD | F41 |
| 5 | Sketch-to-CAD | F42 |
| 6 | Modification by language | F40 |
| 7 | Live CAD Agent | F52 |
| 8 | AI CAD chat | exists; F35, F39 |
| 9 | Background execution | exists; F55 |
| 10 | Assembly creation | F32 (done), F43 |
| 11 | Assembly modification | F47 |
| 12 | Exploded views | F46 |
| 13 | Bill of materials | F46 |
| 14 | Material assignment | F44 |
| 15 | Parametric equations | F45 |
| 16 | Macro generation | exists (F27 export); F50 |
| 17 | Engineering change management | F49 |
| 18 | Revision comparison | F48 |
| 19 | Project management | exists; F54 |
| 20 | Multi-CAD | F53 |
| 21 | Desktop application | F51 |
| 22 | Team collaboration | F54 |
| 23 | Security and access control | continuous; F56 |
| 24 | Production deployment | F55, F56 |

## 7. Summary of the outline features

| ID | Feature | Size | Depends on |
|---|---|---|---|
| F33 | CAD-to-Drawing workspace (**detailed**) | L | F24, F18, F13 (+CH-1L, done) |
| F34 | Drawing-to-CAD workspace | M | F25, F18, F16 |
| F35 | Knowledge workspace and cited answers | M | F26, F16, F18 |
| F36 | LLM providers, budgets and evaluation | M–L | F08, F09, F10 |
| F37 | Runtime v2: modular runtime and batching | L | F07, F13 |
| F38 | Modelling vocabulary v2 and CAD-IR 0.3 | XL | F37, F06, F04 |
| F39 | Text-to-CAD v2: model-proposed feature graphs | L | F36, F38 |
| F40 | Modification v2 | L | F39, F21 |
| F41 | STEP reconstruction | XL | F22, F38, F39 |
| F42 | Drawing-to-CAD v2 and Sketch-to-CAD | XL | F34, F39, F36 |
| F43 | Assembly workspace | XL | F32, F23, F18 |
| F44 | Materials and mass properties | M | F07, F18 |
| F45 | Parameters, equations and tolerances | L | F38, F40 |
| F46 | BOM and exploded views | M–L | F43, F44 |
| F47 | Assembly modification and drawings | XL | F43, F46, F33, F45 |
| F48 | Revision comparison v2 | M–L | F39, F33, F17 |
| F49 | Change management v2 | L | F48, F43, F33, F21 |
| F50 | AI-authored automations | M–L | F27, F39 |
| F51 | Desktop v2 (Windows installer) | L | F20, F31 |
| F52 | Live CAD Agent for FreeCAD | XL | F51, F19, F39, F40 |
| F53 | Multi-CAD verification (Onshape live) | M, blocked | F28 |
| F54 | Team collaboration | L | F14, F18 |
| F55 | Production platform | L | F13, F11 |
| F56 | Observability and hardening v2 | L | F55, F30 |

Size: M = 1–2 sessions, L = 2, XL = 3 (XL features may split at `/start-feature`). Roughly 50–60 sessions in total; there are deliberately no dates (master plan §6).

## 8. Session strategy (deliverable N)

### 8.1 The loop is unchanged

`/start-feature Fxx` → build → `/finish-feature` → `/clear`, with `/checkpoint` mid-feature (WORKFLOW.md). The brief's twelve session steps map onto it like this:

| Brief step | Where it happens |
|---|---|
| 1 Inspect state | `/start-feature` reads PROGRESS and runs the tests before trusting notes |
| 2 Read the spec | The feature file (outline specs are rewritten to detailed and wait for your go-ahead) |
| 3 Dependencies | Ledger check; the spec's Precondition line |
| 4 Plan | Ten-line plan printed before building |
| 5–7 Backend, frontend, real CAD | **Reordered for CAD features: spike and real CAD first**, then engine, persistence, API, web. The CAD facts decide what the API can promise. |
| 8–10 Test, fix, regression | Definition of done; collected-id comparison with the previous tag |
| 11 Documentation | `/finish-feature` updates PROGRESS, CODEMAP, DECISIONS, CONTRACTS |
| 12 Handoff | PROGRESS handoff and "Safe to run /clear now" |

### 8.2 Rules added by v2 (already written into every new spec's Definition of done)

1. **Surface rule**: reachable from API and web unless the spec says otherwise.
2. **Real acceptance**: CAD behaviour proven on real FreeCAD on Linux **and** Windows, re-inspected in a fresh process.
3. **Evidence labels** in the PROGRESS Tests column (mock, real FreeCAD Linux/Windows, synthetic, live, real model).
4. **Flaky tests are not passes** (TESTING_STRATEGY.md §6).

### 8.3 Chore CH-1L (Linux baseline) replaces CH-1 as the F33 precondition

**CH-1L: Linux baseline with FreeCAD 1.1.x.** Recorded on 2026-12-22 under PROGRESS → Environment facts (CH-1L): FreeCAD 1.1.4 at `/snap/bin/freecad.cmd`, the FreeCAD-marked tests and the non-FreeCAD suite run and pass. F33 stops and asks if PROGRESS has no verified Linux FreeCAD 1.1.x entry.

**Windows is deferred by the owner, not blocked.** No Windows machine is available. The steps below are the CH-1 Windows plan and stay unrun until a machine exists (PROGRESS → Open issues: "Windows never verified; deferred by owner, not blocked"). Do not claim Windows works anywhere.

Deferred Windows steps. Paste into Claude Code on the Windows machine, in the repository root, when one is available:

```text
Chore CH-1 (Windows baseline). Do not start a feature. Branch chore/CH-1-windows-baseline.
1. Run git status and report any uncommitted work before doing anything else.
2. Create a venv with the installed Python (record the version), pip install -r requirements-dev.txt.
3. Set FREECAD_CMD to FreeCAD 1.1.x freecadcmd.exe; run python scripts/doctor.py and record every line.
4. Run: python -m pytest -m "not freecad and not integration and not ollama and not onshape" -q
   then: python -m pytest -m freecad -q
   Record pass/fail counts. For every failure, decide: Windows defect, test assumption (e.g. /proc paths), or flake. Fix only test assumptions; log the rest in PROGRESS Open issues.
5. Measure: FreeCAD process start time (median of 10 runs of scripts/smoke_test.py or one primitive), and the F24 flagship drawing test duration.
6. Record FreeCAD's bundled Python version (freecadcmd -c "import sys; print(sys.version)").
7. Build the web app (npm ci, npm run build) and run the server; open the app in Edge and run the flagship chat with MockAdapter, then with FreeCAD.
8. Write all facts into PROGRESS.md -> Environment facts under "Windows (CH-1)" and commit. Do not mark any feature done.
```

### 8.4 Other chores

| Chore | When | What |
|---|---|---|
| Test stability | Before F33 (recommended) | Replace polling waits in job, approval and bridge tests with explicit synchronisation; fix the new bridge race (AUDIT §1.1) |
| Docs repo notice | Any time | Superseded notice in `agentic-ai-cad-automation-docs` README (decision 11) |
| Legacy removal | After F37 | Remove the legacy operation path and routes once nothing imports them (AUDIT §6) |

### 8.5 Exact next steps

1. Review this blueprint; answer section 4.
2. Commit the blueprint (patch or branch `plan/v2-blueprint`) to `main`.
3. Windows is deferred; chore CH-1L (Linux) is done (§8.3). Optionally the test-stability chore.
4. Start CAD-to-Drawing in Claude Code:

```text
/start-feature F33
```

## 9. Risks, assumptions and unresolved decisions (deliverable O)

### 9.1 Risks

| Risk | Likelihood | Impact | Handling |
|---|---|---|---|
| TechDraw sections/details/hidden lines do not work headless on Windows | medium | Drawing features reduced on that OS | F33 stop rule: capability rows `unsupported`, feature still ships |
| FreeCAD process start is slow on Windows | medium | Slow drawings and plans | Measure on Linux (CH-1L); Windows deferred; F37 batching |
| Local models too weak for feature-graph drafting | high | F39 needs cloud models | F36 measures first; decision 6 |
| Feature reconstruction (F41) and drawing reading (F42) coverage is low on real files | high | Users see many "not explained" results | Honest coverage reports; scope to prismatic and turned parts |
| Scope: 24 features is a large roadmap for one developer | high | Slow progress | Strict one-feature sessions; milestones deliver value independently; XL features may split |
| FreeCAD 1.x behaviour changes between minor versions | medium | Tests break on upgrade | Version gate; capability probes; per-version evidence |
| Continued flakiness erodes the "existing tests pass" rule | medium | False confidence | Quarantine policy and stability chore |

### 9.2 Assumptions

- The Windows machine has FreeCAD 1.1.x installed (CLAUDE.md, the Stage 1 brief).
- The first users are individual engineers and students on one Windows machine (master plan §10).
- Claude Code remains the build tool, with `/clear` between features.
- MecAgent facts are vendor statements read on 2026-12-16/17; nothing was observed first-hand.
- No live Onshape account or SOLIDWORKS licence will be available soon (F53 may stay blocked).

### 9.3 Unresolved decisions (owner: you, unless a feature says otherwise)

| Decision | Needed by |
|---|---|
| Licence | F51 |
| Cloud provider choice and consent wording | F36 |
| Container FreeCAD version | Any server use |
| Vector store on servers: Chroma or pgvector | F55 |
| Installer technology (Inno Setup vs MSIX) and code signing | F51 |
| Approver-differs policy default | F49 |
| E-mail provider for invitations | F54 |
