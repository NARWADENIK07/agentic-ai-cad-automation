# F21 — Parameter change and impact analysis

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F04, F11, F13 |
| Spec depth | outline |
| Branch | `feature/F21-change-impact` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F21`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Before a parameter changes, show what it affects: dependent features, expected geometry change, and downstream artifacts. Then execute the change as a reviewed, staged revision.

## 2. Read first

- `docs/plan/CONTRACTS.md` C14, C15
- `docs/plan/CODEMAP.md` (modify_parameter, revisions, change tables)
- If the earlier Engineering Change Impact & Compliance project is available, its schemas and examples

## 3. Build

- Dependency graph from the feature tree and parameter references.
- `change_requests` and `impact_reports` workflow: request → dry-run on a staged copy → impact report → approval → execution → validation.
- Dry-run measures before/after bounding box, volume, hole positions and flags features whose state changed or failed.
- Report lists affected features and, as later features land, affected assemblies and drawings. Unknown downstream artifacts are listed as 'not analyzed', never as 'none'.
- Agent intent `modify_existing` using this workflow; approval is always required.

## 4. Out of scope (do not build)

- Regulatory compliance judgments
- Cost or manufacturing analysis

## 5. Contracts touched

Adds impact report schema (log in CONTRACTS).

## 6. Tests required

- Hole diameter 8 → 10 mm: report lists the hole feature and the new volume; source untouched until promotion
- A change that breaks a downstream feature is reported as failed in the dry-run, not applied
- Unknown downstream artifacts appear as 'not analyzed'

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Impact report visible through the API and (if F18 is done) the UI
- [ ] Every change produces a new revision with the change request linked
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Impact report schema
- How to add a new downstream analyzer

_Not yet written._
