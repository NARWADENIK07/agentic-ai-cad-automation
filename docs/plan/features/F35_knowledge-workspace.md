# F35 — Engineering knowledge workspace and cited answers

| | |
|---|---|
| Phase | 8 Product surface |
| Milestone | M8 |
| Depends on | F26, F16, F18 |
| Spec depth | outline |
| Branch | `feature/F35-knowledge-workspace` |
| Estimated size | M (1 to 2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F35` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** MecAgent lets users add 'General Knowledges' and answer engineering questions with sources. We have the RAG engine and API (F26) but no screen and no answer path. Ship a Knowledge page and a question intent whose answers cite project passages and never set CAD values on their own.

**User workflow.**

1. Open Knowledge in a project; upload PDF, DOCX, Markdown or text and rule packs; watch indexing progress.
2. In chat ask a question ('What edge distance do our shop rules require for M8 holes?').
3. The answer is built only from retrieved passages, each sentence citing a passage, with the label 'closest passages, may not be relevant'.
4. If nothing relevant is found, the answer says so and shows no invented text.
5. A value from an answer reaches a design only if the user types or explicitly confirms it in a later request.

## 2. Read first

- `knowledge_engine/`
- `backend/app/services/knowledge.py`
- `backend/app/api/v1/knowledge.py`
- `agent_core/knowledge_hints.py`
- `agent_core/requirements/fields.py`
- CONTRACTS C20
- ADR D-037
- `docs/plan/reports/F26_retrieval.md`

## 3. Build

### Functional requirements

- Knowledge page: list, upload, delete, chunk viewer; rule packs: list, upload, deactivate; search box.
- New non-executable intent `knowledge_question`: retrieve, then ask the model to answer only from the passages with citation ids.
- Citation validator: every sentence must cite a retrieved passage id; otherwise the answer is replaced by the passage list.
- Answers stored as assistant messages with their citations.

### Non-functional requirements

- Zero uncited sentences shown to the user (validator enforced).
- Similarity score never shown as confidence (F26 finding).
- Works offline with the `hashing` embedder.

### Backend tasks

- Intent spec and answer node in `agent_core`; citation validator; ingestion as a job (`knowledge_ingest`). No new CRUD, search or rule-pack routes: the F26 routes are reused.

### Frontend tasks

- `features/knowledge/*` pages; chat `AnswerCard.tsx` with citation chips and a passage drawer.

### CAD integration tasks

- None.

### Database changes

- None (answers are messages; knowledge tables exist).

### API changes

- `POST /projects/{pid}/knowledge` changes from 201 to 202 with a job (sync kept behind `?wait=true`). Existing and reused without change: list, get, chunks, delete and search under `/knowledge`, and the `/rule-packs` routes. The only new API is the cited answer, which goes through the existing request route.

## 4. Out of scope (do not build)

- Using retrieved values automatically in plans.
- BGE-M3 or new embedders.

## 5. Contracts touched

- C20: answer shape with citations (ADR).
- C11: 202 on knowledge upload.

## 6. Tests required

### Unit

- Citation validator (good, missing, foreign ids).
- Answer node with the fake provider; 'not found' path.

### Integration

- Gold set questions through the request API with the fake provider; `-m ollama` live run reported.

### End to end

- Playwright: upload `tests/fixtures/knowledge/shop_rules.md`, ask a gold question, see a cited answer; hostile passage rendered as text.

### Acceptance criteria

- On the gold set: 0 uncited sentences; unanswerable questions answered 'not found' in at least 9 of 10 cases with the default local model (measured and reported).

## 7. Definition of done

- Every test listed in section 6 passes; existing tests do not regress (collected test ids compared with the previous `Fxx-done` tag).
- Surface rule: the capability is reachable from the API and the web app (and the agent where section 3 says so). Engine-only reach needs an explicit line in section 4.
- Real acceptance: anything that touches CAD is proven on real FreeCAD on Linux **and** on the CH-1 Windows machine (deferred, unverified; Linux acceptance is mandatory, see PROGRESS Open issues), inspected in a fresh process. MockAdapter results never count as acceptance.
- `ruff check .`, `ruff format --check .` and (for web changes) `tsc --noEmit` are clean; `docs/openapi.json`, `apps/web/src/services/api-schema.ts` and the capability matrix are regenerated when they change.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets in logs; untrusted content stays data.
- ADR (if any contract or decision changed), CONTRACTS version bump, CODEMAP, PROGRESS (with evidence in the Tests column), user docs and known limitations updated; committed and tagged.

## 8. Handoff

Record in PROGRESS: evidence per platform (Linux, Windows), measured numbers named in section 6, open issues found, and which later features this unblocks.

## 9. Complexity and risks

Estimated complexity: **M (1 to 2 sessions)**. The F26 routes take the CRUD, search and rule-pack work out of the backend. The size stays M because the citation validator, the answer intent, the Knowledge page and the measured gold set remain.

| Risk | Handling |
|---|---|
| Small local models ignore the citation format | Validator falls back to showing passages only. |
| chromadb advisories (L-01) | Stays an optional extra; hashing works without it. |
