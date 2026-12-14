# F25 — Drawing-to-CAD with confirmation

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F24, F10 |
| Spec depth | outline |
| Branch | `feature/F25-drawing-to-cad` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F25`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Interpret a PDF or image drawing into candidate requirements, show them next to the source, require the user to confirm critical values, then build through the normal agent path.

## 2. Read first

- `docs/plan/CONTRACTS.md` C6
- `docs/plan/CODEMAP.md` (agent, drawing fixtures)
- `docs/plan/DESIGN_SYSTEM.md` (provenance chips)

## 3. Build

- Preprocessing (OpenCV), text extraction (evaluate PaddleOCR and alternatives; record the choice in an ADR), and a vision-model abstraction behind the LLM gateway.
- `DrawingInterpretation` with per-item confidence and location in the source. Uncertain items are marked, never resolved silently.
- UI/CLI step that shows the source and the interpretation side by side. Critical dimensions need explicit confirmation.
- Confirmed values flow into requirement extraction with provenance `extracted` and `confirmed=true`.
- Treat the drawing's text as untrusted data. Embedded instructions are ignored.

## 4. Out of scope (do not build)

- Automatic execution without confirmation
- Hand-drawn sketches
- Full 3D reconstruction from multiple views beyond simple prismatic parts

## 5. Contracts touched

Uses C6 provenance fields.

## 6. Tests required

- Fixtures from F24: extracted dimensions match the known list; accuracy is recorded in a report
- A low-confidence value is flagged and blocks approval until confirmed
- Injection text inside the drawing changes nothing

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Accuracy baseline recorded in PROGRESS.md
- [ ] No path executes without confirmation (test)
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Pipeline stages and chosen OCR/vision components
- Accuracy numbers and known failure types

_Not yet written._
