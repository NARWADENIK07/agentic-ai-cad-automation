# F26 — Engineering knowledge (RAG) and rule packs

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F11, F10 |
| Spec depth | outline |
| Branch | `feature/F26-knowledge-rag` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F26`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Let users upload standards, material notes and company rules; retrieve them with citations, project-scoped, and use them in requirement extraction and rule checks.

## 2. Read first

- `docs/plan/CONTRACTS.md` C4, C11
- `docs/plan/CODEMAP.md`
- `docs/plan/DECISIONS.md` D-004

## 3. Build

- Loaders (PDF, Markdown, DOCX, TXT), chunking, embeddings (BGE-M3 or a smaller evaluated model; record the choice), ChromaDB store. This is where Chroma is first introduced.
- Retrieval is scoped to authorized projects; tests must prove cross-project isolation.
- Answers and requirement hints cite their sources. Retrieved text is untrusted data.
- Engineering rule packs as YAML (for example minimum hole edge distance) evaluated deterministically by the validator, not by the LLM.
- Upload limits, type checks, isolated processing.

## 4. Out of scope (do not build)

- Internet crawling
- Treating retrieved text as authority for compliance

## 5. Contracts touched

Adds knowledge document and rule pack schemas.

## 6. Tests required

- A rule pack violation is reported with the rule id and measured value
- A user cannot retrieve another project's chunks
- Instruction text inside a document does not alter agent behavior
- Retrieval returns the expected chunk for a small gold set

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Chroma and embeddings are optional dependencies with clear install notes
- [ ] Rule results are labeled as configured checks, not compliance
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Ingestion pipeline and storage layout
- Rule pack format

_Not yet written._
