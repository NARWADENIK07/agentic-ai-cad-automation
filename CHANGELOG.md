# Changelog

All notable changes to CAD Studio. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning: see
`docs/release/VERSIONING.md`. The contract version (`docs/plan/CONTRACTS.md`) is stated per release and is separate.

## [Unreleased]

Contracts version 1.57.

### Added
- New modeling operations: datum planes, revolve, groove, linear and polar patterns, mirror, bosses and shells; holes with a
  counterbore, a countersink or a thread. A thread (M2 to M24, coarse) is a tapping-drill bore, not a modeled thread; the drill
  values have not been checked against the ISO or DIN text. They work in workflows and in CAD-IR 0.3; the chat does not make them yet.
- Sketches with lines and arcs, slots, rounded rectangles and construction lines. A sketch, pad or pocket can follow a face that is
  chosen by a rule.
- CAD-IR 0.3 describes such parts, for example a flange, a shaft with a keyway or an enclosure.
- The chained steps of a plan or a drawing run in one FreeCAD process. Measured on one Linux computer: a test drawing 5.55 times
  faster, a plate in three steps 2.82 times. Exports, inspections and assemblies still start FreeCAD for each call.
- The app says when FreeCAD could not be ended after a stop or a time limit and may still be running.
- MCP server (`python -m mcp_server`) and assistant tokens (Settings, Assistants): Claude and other assistants can propose parts,
  answer questions and read results. Their tools and their token cannot approve.

### Changed
- The edges of a fillet or chamfer are chosen again by a stored rule after every change. A change is refused, and nothing is saved,
  when the rule finds other edges, or when another size would change with it.
- The live add-on must be installed again after this update (`python scripts/install_freecad_addon.py`); an older one is refused.
- A hole through two flanges counts as two holes, each with its own depth. In a drawing, holes behind each other on one axis get
  one callout; the others are listed as skipped.

### Fixed
- The size of a part with rounded edges that run around a curve was reported too large. Such a part could not be drawn or exported
  to IGES, and STEP exports, the 3D preview and assemblies showed a wrong size. Tested on Linux with FreeCAD 1.1.4 (all 660 tests on
  real FreeCAD, 1 of them skipped as before); not verified on Windows.
- A drawing that shows a round outline, such as a disc or a plate with round ends from above, was refused, because the overall size was
  read too small. It is now made. Tested on Linux with FreeCAD 1.1.4; not verified on Windows.
- The collision check of assemblies skipped parts whose outer boxes overlap by up to 0.01 mm. It now skips a pair only when the boxes
  are more than 0.01 mm apart, so a small overlap can be reported that was not reported before. The limit is still the shared volume.
- A pad could not change after its upright edges were rounded or chamfered.
- Two holes of one diameter on one axis with a gap between them were reported as one hole, with a depth that could include the
  gap, and drilling the second one was refused.
- A new part gets the name that the request says ("named cover_a"). A name that is taken, not allowed or not clear is asked;
  before, the part was called `box_2` without a word.
- An assembly whose joint was not solved could pass validation (seen on FreeCAD 1.0.0). Every joint is now also checked
  against the two selected faces (`joint_faces_<joint_id>`).
- A unit or a size that the request does not state is no longer taken from the language model; the person is asked. Numbers
  that the model writes as text are read.
- A shape that the studio cannot build (an L-shaped bracket, a tube, a sphere, a box with a slot) is refused. Before, it could be
  built as a box or a cylinder and reported as completed.
- Assemblies are solved on FreeCAD 1.0.x, so they are no longer refused there. Drawings still need 1.1.

## [0.1.0-beta.1] - 2026-12-16

First beta. Contracts version 1.14.

### Added
- CAD core (F00-F07): contracts (results, errors, units, ids, logging), hardened FreeCAD executor, primitives, sketches,
  pad and pocket, holes, fillets, chamfers, parameter changes, staging and revisions, CAD-IR 0.1 with a translator,
  the adapter layer (FreeCAD adapter, mock adapter, capability report).
- Agent (F08-F10): LLM gateway (Ollama, fake provider), requirements and clarification, plan, approval, execution,
  independent validation and report. The model never executes code.
- Platform (F11-F14): persistence and audit log (SQLite default, PostgreSQL supported), API v1, background jobs with live
  events, authentication and roles.
- Interface (F15-F20): web app, chat workspace, 3D viewer and artifact panel, project screens, local CAD bridge, desktop shell.
- Engineering intelligence (F21-F27): parameter change with impact analysis, STEP/IGES/STL import and export, assemblies,
  CAD-to-drawing, drawing-to-CAD with confirmation, knowledge (retrieval) and rule packs, workflows and batches.
- Multi-CAD (F28): Onshape adapter, tested against a synthetic server only.
- Security (F30): review, 9 defects fixed, 374 security tests, known-limitations register.
- Release (F31): version file, container stack, packaging, user documentation, examples, release checklist.

### Not included / not verified
- SOLIDWORKS adapter (F29) was skipped: no licensed machine.
- No live Onshape call has been run.
- Windows has not been run.
- The CI workflow had not been executed at release. (First run afterwards, 2026-12-16: dependency audit and clean install
  passed, the Python test job failed for want of Qt system libraries; fixed the same day, CI passes.)
- No external penetration test.
