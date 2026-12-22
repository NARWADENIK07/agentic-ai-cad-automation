# Reference product analysis: MecAgent

Deliverable A of the v2 blueprint (`BLUEPRINT.md`). Researched 2026-12-16 to 2026-12-17 from public pages only. No account was created and the product was not run, so **nothing here was observed first-hand**. Statements are paraphrased; vendor claims are labelled as such.

## 1. Method and labels

| Label | Meaning |
|---|---|
| **Verified** | Stated on MecAgent's own pages (home, product pages, user guide, release notes) or in a named press article. Still a vendor claim unless noted. |
| **Inferred** | Our reading of indirect evidence. Each row gives the evidence. Treat as a hypothesis. |
| **Unknown** | Searched for, not found. Absence of evidence, not evidence of absence. |
| **Proposed** | What Agentic CAD Studio should do, with the feature that does it. |

Sources are listed in section 8.

## 2. What MecAgent is (verified)

- An AI copilot for commercial CAD that generates and edits parts, assemblies and drawings from text or a spec sheet.
- A **Windows desktop app** (Windows 10/11, 64-bit) that runs **beside** the CAD program as its own window, not as an add-in, and detects a running CAD session. A firewall must allow its proxy host.
- Two modes: **Live CAD Agent** (chat that acts in the open part or assembly) and **Background CAD Tasks** (long jobs on MecAgent's servers that continue when the app is closed).
- Native CAD today: SOLIDWORKS, Autodesk Inventor (2024–2026 tested), Siemens NX (added in 2.19.0, 14 Dec 2026). Listed as coming: CATIA V5, 3DEXPERIENCE, Fusion, Solid Edge, Onshape, Creo. Other CAD users get STEP and PDF from the web app.
- Pricing by monthly token budget with four model tiers (Light, Medium, High, Max; the guide also lists Extra Light and Fast). Free plan is non-commercial; paid plans add background tasks, privacy mode, team workspace and admin controls; enterprise adds shared budgets and optional fine-tuning.
- Security statements: customer CAD files are not used for training; a SOC 2 examination is stated as completed.
- Press (DEVELOP3D, Oct 2026): V2 runs a frontier model through MecAgent's own agent harness inside SOLIDWORKS; the company reports more than 35,000 installs; a demo built a roughly 56-part RC helicopter in under five hours of unattended runtime; an Onshape variant is planned.

## 3. Capabilities

### 3.1 Verified capabilities

| Area | What is stated | Source |
|---|---|---|
| Text-to-CAD | Input: description with dimensions, optionally a spec sheet, sketch, photos or PDFs. Output: a native part with a feature tree in SOLIDWORKS, Inventor and NX (vendor claim: editable, rebuilds on dimension change); STEP for other CAD. Refinement in plain language. Live or background. | text-to-cad page |
| STEP-to-CAD | A separate product; press describes STEP to SLDPRT with a reconstructed feature tree. | release 2.0.0, DEVELOP3D |
| CAD-to-Drawing | Input: a part, optional assembly context; a project wizard drafts many parts to one standard. Output: native drawing plus PDF. Views include sections, details and a 3D view; dimensions, datums, feature control frames and GD&T. Title block with general tolerances, standard, sheet, scale; the user's own empty template can be used. ISO or ASME Y14.5; A4 to A0. Background turnaround 30 minutes to 10 hours since 2.14.0 (was 24–48 h). | cad-to-drawing page, release notes |
| Drawing-to-CAD | Background task. PDF pages are also read as four zoomed quarters (2.16.0). | user guide, release notes |
| Assemblies | Design in assembly context and mate; add parts to assemblies; replace parts (demo); motion studies. | home, user guide |
| Exploded views | Supported for assemblies, step by step or by macro. | user guide |
| BOM | The guide shows a macro that exports the assembly BOM to Excel; press lists assembly-to-BOM. The guide describes no dedicated BOM feature. | user guide, DEVELOP3D |
| Materials | Apply materials and appearances to all parts in one request and update mass. | user guide |
| Equations | Global variables and equations drive dimensions, including configurations. | user guide |
| Macros and automations | The agent writes reusable macros; saved to My Automations; run with one click; share, remix, merge, import; a public automations library; Macro Mode forces a macro. | user guide, release notes |
| Knowledge | "General Knowledges": folders of user files the agent uses. An earlier "Mechanical Expert" answered with citations from PDF sources. | user guide, G2 listing |
| Context | Selected objects are sent with the message; `@` adds features, sketches, planes and components (2.19.0); a screen markup tool annotates the CAD window (2.17.0). | release notes |
| Approval | Model-changing steps ask for confirmation unless the user turns on auto-accept. | user guide |
| Other demos | Configurations, motion, drawing templates, manufacturing process changes, tolerance stack-up, defeaturing for FEA, bulk material conversion with property export. | home page |
| Languages | Interface translated into 26 languages (2.0.2). | release notes |

### 3.2 Stated limitations (verified)

- Nothing should be released without engineering review, especially tolerances and GD&T; no certification or compliance guarantee.
- Weak on vague requests and on freeform or class-A surfacing.
- Company rules apply only if supplied as knowledge.
- Non-native CAD gets STEP and PDF only.
- The user guide describes **no undo feature**; it suggests restarting from a saved macro version.
- Drawing tasks use a dedicated harness, so the model tier does not apply to them.

### 3.3 Inferred capabilities (hypotheses)

| Hypothesis | Evidence | Confidence |
|---|---|---|
| The live agent acts by generating and running code (macros or API calls) inside the CAD process | Macro-centric product history (macro generator since 2025), an "auto-accept tool executions" setting, CAD-crash retry in 2.19.0 | medium |
| Background tasks run real CAD instances on MecAgent servers | "Runs on our servers so your CAD stays free"; "background tasks still run in SOLIDWORKS" (2.15.0); native files saved for specific Inventor versions | medium |
| No independent geometric verification is published | Product pages ask for engineering review and describe no validation step | low (absence only) |
| No revision control, PDM-style change management or revision comparison | Not mentioned in guide, release notes or pages | low (absence only) |
| Team features are limited to a shared workspace and admin controls | Plan table | medium |
| Data leaves the user's machine to MecAgent and its model provider | Server-side background tasks, proxy host, token billing, privacy mode as a paid option | high |

### 3.4 Unknown

Accuracy figures for any workflow; how drawings choose dimensions; how STEP reconstruction handles failures; offline or self-hosted operation; API access; collaboration beyond a workspace; audit trails.

## 4. Feature comparison matrix

Status columns for Agentic CAD Studio come from `AUDIT_2026-12-17.md` (COMPLETE, PARTIAL, NOT IMPLEMENTED, NEEDS VERIFICATION, BLOCKED).

| # | Vision capability | MecAgent | Agentic CAD Studio today | Proposed (feature) |
|---|---|---|---|---|
| 1 | CAD-to-Drawing | Verified (rich: sections, details, GD&T, templates) | PARTIAL: engine only (F24), no API/UI, third-angle only | F33, then F47 |
| 2 | Drawing-to-CAD | Verified (background) | PARTIAL: plates only, API only (F25) | F34, F42 |
| 3 | Text-to-CAD | Verified | PARTIAL: plate, box, cylinder; never run on a real model | F36 → F39 |
| 4 | STEP-to-CAD | Verified (reconstructed tree, vendor claim) | PARTIAL: geometry import + hole recognition (F22) | F41 |
| 5 | Sketch-to-CAD | Verified as an input to Text-to-CAD | NOT IMPLEMENTED | F42 |
| 6 | CAD modification by language | Verified | PARTIAL: one length per change (F21) | F40 |
| 7 | Live CAD Agent | Verified (core mode) | NOT IMPLEMENTED (bridge runs separate processes) | F52 |
| 8 | AI CAD chat | Verified | COMPLETE for the beta scope; NEEDS VERIFICATION with a real model | F35, F39 |
| 9 | Background CAD execution | Verified (server-side, hours) | COMPLETE single-process (jobs, workflows, batches) | F55 |
| 10 | Assembly creation | Verified | PARTIAL: adapter only; BLOCKED on FreeCAD 1.0.x (F32) | F32, F43 |
| 11 | Assembly modification | Verified (replace parts) | NOT IMPLEMENTED (risk rule only) | F47 |
| 12 | Exploded views | Verified | NOT IMPLEMENTED | F46 |
| 13 | Bill of materials | Partly verified (macro export) | NOT IMPLEMENTED | F46 |
| 14 | Material assignment | Verified | NOT IMPLEMENTED | F44 |
| 15 | Parametric equations | Verified | NOT IMPLEMENTED (parameter refs only) | F45 |
| 16 | Macro generation | Verified (model-written macros) | PARTIAL: deterministic macro export from workflows (F27) | F50 (workflows, not code) |
| 17 | Engineering change management | Unknown | PARTIAL: change requests with impact report (F21) | F49 |
| 18 | Revision comparison | Unknown | PARTIAL: checks and file facts only (F18) | F48 |
| 19 | Project management | Unknown beyond chats and work folders | COMPLETE (projects, documents, revisions, jobs, audit) | F54 |
| 20 | Multi-CAD | Verified (3 native, 6 announced) | PARTIAL: FreeCAD; Onshape synthetic only; SOLIDWORKS skipped | F53 |
| 21 | Desktop application | Verified (Windows) | PARTIAL: Linux window around a separate server | F51 |
| 22 | Team collaboration | Verified (workspace, admin) | PARTIAL: org roles; no invites or reset | F54 |
| 23 | Security and access control | Verified statements (SOC 2, no training) | COMPLETE for beta (F30) with 22 registered limits | F54–F56 |
| 24 | Production deployment | SaaS | PARTIAL: one-process Compose stack | F55, F56 |

## 5. Where we should deliberately differ

These are product decisions, not gaps. Each keeps a rule already in `CLAUDE.md` or the master plan.

| MecAgent approach | Our approach | Why |
|---|---|---|
| Model-written macros run in the CAD session (inferred) | The model writes **data** (CAD-IR, workflows); only registered, typed operations run (rule 4) | Safety and reproducibility; every step is validated and auditable. F50 gives the automation value without running model code. |
| Engineering review is left to the user | **Independent validation** decides success (rule 6); every drawing dimension re-measured | A copilot that says "pass" must be right; this is our strongest differentiator. |
| Server-side processing; data leaves the machine | **Local-first**: FreeCAD and Ollama on the user's machine; cloud models only with per-project consent (F36) | Privacy for engineering IP; works offline; no per-token cost by default. |
| No described undo; restart from macro | Staged copies, revisions, rollback; live mode in an **undoable transaction** (F52) | Users can always go back. |
| Commercial CAD only | **FreeCAD first** (free, open), Onshape next, commercial CAD only with licensed test machines | Accessible to students and small shops; honest capability labels. |
| Opaque accuracy | Published evaluation numbers per model (F36), accuracy reports (F25, F42) | Trust through evidence. |

## 6. Where MecAgent is clearly ahead (and what that means for the order of work)

1. **Breadth of modelling**: arbitrary parts from text in commercial CAD. We need F37, F38, F36 and F39 before this is comparable.
2. **Drawing richness**: GD&T, sections, details, templates, multi-part projects. F33 closes most of the gap except GD&T (F45, F47).
3. **Live in-CAD experience** with selection context. F52, which depends on the modelling stack being trustworthy first.
4. **Windows desktop distribution**. F51; our Windows path is entirely unverified today, which is why chore CH-1L (Linux baseline) came first and Windows is deferred.

## 7. Positioning statement (proposed)

*An open, local-first AI engineering copilot for FreeCAD that proves its work: every model and drawing it produces is checked against independent measurements before it is saved, and nothing it does is ever a script you have to trust.*

## 8. Sources

- MecAgent home page: https://mecagent.com/
- Text-to-CAD: https://mecagent.com/text-to-cad
- CAD-to-Drawing: https://mecagent.com/cad-to-drawing
- User guide (v2.0): https://mecagent.com/user-guide
- Release notes: https://mecagent.com/release
- DEVELOP3D, "MecAgent targets complex CAD tasks with GPT-6 Astra powered V2" (7 Oct 2026): https://develop3d.com/cad/mecagent-targets-complex-cad-tasks-with-gpt-6-astra-powered-v2/
- G2 listing (older feature descriptions): https://www.g2.com/products/mecagent/reviews
