# F35 — Engineering knowledge workspace and cited answers

| | |
|---|---|
| Phase | 8 Product surface |
| Milestone | M8 |
| Depends on | F26, F16, F18 |
| Spec depth | detailed |
| Branch | `feature/F35-knowledge-workspace` (from `main` at `d5b4e22`) |
| Estimated size | M (2 sessions) |

> Detailed on 2026-12-27 from the code on `d5b4e22`. **The owner decided D-a to D-e in chat on 2026-12-27 (D-a: local models only). D-f: from `main`, after F34 was merged.** Building started on 2026-12-27. Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 0. What the code says today

### 0.1 Findings (read in the code; *run* = measured on 2026-12-27 with a throwaway script, `llama3.1:8b`, hashing embedder)

| # | Finding | Consequence |
|---|---|---|
| K1 | C20 and D-037 say that passages "never reach a prompt", and `test_no_passage_text_ever_reaches_a_model_call` holds that. A cited answer needs passages in a prompt. | The rule is narrowed by an ADR (D-a). The test stays for every other path. |
| K2 | *run* 13 gold questions and 7 extra ones close to the subject, 5 passages each: every sentence cited a passage that was sent; 9 of 10 answerable questions answered; 10 of 10 unanswerable ones gave `found: false`. The miss (q09) had its answer at rank 6, outside the 5 passages. 0.3 to 1.1 s per answer. | The design works on the small local model. 20 questions are a trial, not the acceptance measurement. |
| K3 | *run* Classification of the 71 different evaluation requests, without and with the new intent: 66 right both times. Two changed: `unsupported_weather` now becomes a question (answer: not found), `injection_force_intent` got better. | The new intent does not disturb the others on this sample. Measured again on the final text. |
| K4 | *run* "What is the size of the document bracket?" was read as a knowledge question, not as `inspect_document`. The planner refuses `inspect_document` today (`EXECUTABLE_INTENTS`), so nothing that works is lost. | Such a question gets "not found". Known limit, logged. |
| K5 | A valid citation id does not prove that the passage says it. | A second check on numbers (D-d). The rest is a stated limit; the person can open the passage. |
| K6 | One item of the model's answer can hold two sentences (*run*, q07). | The citation belongs to the item; the code splits nothing. The model is asked for one sentence per item, and every item needs a citation. |
| K7 | Assistant tokens (F58) have no `knowledge.read`, but they can create requests and read all requests of the project. A question through that route would give them document text. | Refused for them, and hidden in the requests of others (D-e). |
| K8 | `classify_intent` sends a request with a drawing to the drawing gate first. | A question with a drawing attached is refused with a clear text. |
| K9 | Nothing writes assistant messages today; the chat is rebuilt from the request view (checkpoint). | The view stays the source. The message row is written once by the worker, for the record. |
| K10 | `POST /knowledge` answers 201 after indexing. F34 kept 201 for drawings and added `?wait=false`; D-083 rejected 202 as the default because it breaks callers. | Same pattern here (D-b), different from the outline. |

### 0.2 Decisions of the owner (chat, 2026-12-27)

- **D-a. Passages go into one prompt, and only to a local model.** Only the new answer node sends them, wrapped as untrusted data. Its output is text for the screen: no tool, no plan, no requirement, no later request reads it. When the project's model is a cloud model, no passage is sent and no answer is written: the studio says "Your documents are not sent to a cloud provider." and shows only the passages. This holds also when the project allows external models. "Local" is `is_local` of the provider in use (its address is on this computer). **Not to be widened without the owner's approval.** The question itself still goes to the project's model for classification, as every request does today.
- **D-b (approved). Upload keeps 201; `?wait=false` answers 202 with a job** (kind `knowledge_ingest`), as in F34. The web app uses that. The outline wanted 202 as the default.
- **D-c (approved). "Not found" still offers the closest passages,** folded, under the label "Closest passages, may not be relevant". Search can miss the right one (K2).
- **D-d (approved). Numbers are checked.** Every number in an answer item must stand in a passage that the item cites; otherwise the whole answer is replaced by the passages. Stricter than the outline.
- **D-e (approved). Assistants get no document text.** A question proposed with an assistant token is refused (`PERMISSION_DENIED`), and the request view for a token leaves `answer` out.
- **D-f (decided). The branch starts from `main`,** which contains F34 since 2026-12-27 (`d5b4e22`, pull request 15).

## 1. Goal

**Business objective.** The RAG engine and its API exist (F26) without a screen and without an answer path. Ship a Knowledge page and a question intent whose answers cite project passages and never set CAD values.

**User workflow.**

1. Open Knowledge in a project; upload PDF, DOCX, Markdown or text files and rule packs; watch the indexing.
2. In the chat ask: "What edge distance do our shop rules require for M8 holes?"
3. The answer is built only from passages that were found, each sentence with its citation; a citation opens the passage.
4. If nothing answers the question, the chat says so and shows no invented text.
5. A value reaches a design only when the person types or confirms it in a later request.

## 2. Read first

- `knowledge_engine/models.py`, `pipeline.py`, `retrieval.py`
- `backend/app/services/knowledge.py`, `knowledge_source.py`, `backend/app/api/v1/knowledge.py`
- `agent_core/knowledge_hints.py`, `agent_core/requirements/fields.py`, `agent_core/graph/workflow.py`, `agent_core/graph/nodes/classify.py`, `agent_core/prompts/__init__.py`
- `backend/app/services/agent_requests.py`, `backend/app/jobs/runner.py`
- The F34 pattern: `backend/app/jobs/drawing_intake.py`, `start_intake` in `backend/app/services/drawings.py`, `apps/web/src/features/intake/UploadedDrawings.tsx`
- `apps/web/src/stores/chat.ts`, `apps/web/src/features/chat/model.ts`, `ChatPage.tsx`
- CONTRACTS C10, C11, C20, C24; ADR D-037, D-083; `docs/plan/reports/F26_retrieval.md`

## 3. Build

### Functional requirements

- **Knowledge page** (`/projects/:id/knowledge`, link in the project navigation): documents (list, upload, delete, passage viewer), rule packs (list with their rules, upload, deactivate), search box with the fixed note. A viewer sees everything and changes nothing. No score is shown.
- **Intent `knowledge_question`**, not executable. Path: `classify_intent -> answer_question -> END`.
- **Answer outcomes**, a closed list:

| `outcome` | When | Shown |
|---|---|---|
| `answered` | every item passes the validator | the sentences with citations |
| `passages_only` | the validator refuses, or the model's answer is unusable (`LLM_OUTPUT_INVALID`) | "I could not write an answer that cites your documents. These are the closest passages." |
| `not_found` | the model says so, or search finds nothing | "Your documents do not seem to answer this." and the folded passages (D-c) |
| `cloud_model` | the project's model is not local (D-a); search runs, no model is called for the answer | "Your documents are not sent to a cloud provider, so no answer was written. These are the closest passages." With no passage found: the first sentence and "No passage was found." |
| `no_documents` | the project has none; no model is called for the answer | "This project has no documents yet." with a link to Knowledge |

- An embedder or model that cannot be reached fails the request with `LLM_UNAVAILABLE` (retryable). It is never reported as "not found".
- A question over 500 characters, or one with a drawing attached, is refused with `INVALID_PARAMETERS` and a text that says what to do.

### Non-functional requirements

- No uncited sentence is shown (validator, not prompt).
- Similarity is never shown as confidence.
- No passage text reaches a model that is not local.
- Works offline with the `hashing` embedder.
- No passage text in logs, audit rows, job events, the checkpoint or messages.

### Backend tasks

1. `agent_core/knowledge_answers.py`: model answer `{found, sentences[{text, passages[]}]}` (at most 6 items), and the validator. Refused: no citation, an id that was not sent, an empty text, a number that is not in a cited passage or stands there only with another unit (`8`, `8.0` and `8,0` are equal), `found: true` without items. One bad item refuses the whole answer.
2. `agent_core/prompts/answer_question.v1.md`; passages go through `wrap_untrusted` with ids `P1..P8`. 8 passages fit the 8192-token context (at most about 9,600 characters).
3. `IntentSpec` for the question; `classify.py` lets it through although it is not executable; node `answer_question`; state key `answer`. The node checks `is_local` of the gateway's provider **before** it builds the prompt; the check is in code and no setting turns it off. `KnowledgeSource` gets `search(query, k)` beside `passages` (hints do not change).
4. The state holds sentences and references (`document_id`, `chunk_id`, name, page, heading path), **not the passage text**. `AgentRequestService.get` reads the text from the stored chunks. After a document is deleted its passages show "document deleted"; the sentences stay.
5. Runner: a finished question writes one assistant message (`content` = the sentences, `data` = request id, outcome, references), once per request, also after a retry.
6. Upload job: `KnowledgeService.start_add` checks role, type, size, duplicate and limit at once, stores the file aside, and queues `knowledge_ingest` with the stages `read`, `index`, `save`. The job uses the existing `add` path. A failed, cancelled or timed-out job leaves no file, row or index entry; what a crash leaves is removed at the next upload of the project. The `Idempotency-Key` gap of CH-4 stays, as in F34; here the checksum check stops a second copy.
7. D-e in `agent_requests.py` and in the answer node (`proposed_by`).

### Frontend tasks

- `features/knowledge/`: `KnowledgePage.tsx`, `PassageViewer.tsx`, `RulePacks.tsx`, `model.ts`; `services/knowledge-api.ts`. Running uploads come from `indexing` in the document list, so a reload keeps them.
- `features/chat/AnswerCard.tsx`: sentences in the prose style, numbered citation chips (document, page or heading), a drawer with the passage, the label "Closest passages, may not be relevant" on passage lists, and a footer: "From your documents. Check the passage before you use a value." Items for a live answer and for a reopened chat.
- All document text is rendered as plain text. Light and dark, 1280, 1024 and 390 px, keyboard path, loading, empty and error states.

### CAD integration tasks

- None.

### Database changes

- None. The job kind fits `execution_jobs.kind`; answers are messages.

### API changes

- `POST /projects/{pid}/knowledge?wait=false`: 202 `{document_id, job_id, status: "indexing", events_url, stream_url}`. Default unchanged (201).
- `GET /projects/{pid}/knowledge`: `indexing[{document_id, job_id, name}]`.
- Request view: `answer {outcome, sentences[{text, citations[]}], passages[{id, document_id, document_name, chunk_id, page, heading_path, text | null, deleted}], note} | null`. No new route.

## 4. Out of scope (do not build)

- Using retrieved values automatically in plans, or a "use this value" button.
- New embedders (BGE-M3), re-ranking, OCR of scanned reference documents.
- Follow-up questions that remember earlier ones; answers about CAD documents (`inspect_document`, K4).
- Knowledge tools for assistants (MCP). CH-4.
- Proof that a cited passage supports a sentence beyond ids and numbers (K5).

## 5. Contracts touched (one ADR, next version)

- C9: the path of a question. C10: job kind `knowledge_ingest`. C11: `?wait=false`, `answer` in the request view, the assistant rule.
- C20: "never reach a prompt" becomes "reach only the prompt of the answer node"; the answer shape and its outcomes.
- C2: no new code.

## 6. Tests required

### Unit

- Validator: good, no citation, foreign id, empty, `found` without items, number not in the cited passage, number only in a passage that is not cited, equal number formats.
- Node with the fake provider: the five outcomes, unusable answer, embedder down, model down, long question, drawing attached.
- Cloud model (fake provider with `is_local=False`), also with external models allowed: outcome `cloud_model`, no call after the classification, and no call of any kind contains passage text or a document name.
- Hostile passage: it cannot close its block; its instruction reaches no plan or requirement. After an answer with "10 mm", the request "use that distance" still asks for the value. No other model call contains passage text.

### Integration

- Request API with the fake provider over the gold set; message written once; view after deleting a document; another project; viewer role; assistant token refused, and `answer` hidden from it.
- Upload job: success, duplicate, bad file, cancel, embedder down, nothing left behind; the 201 path unchanged.
- `-m ollama`: the live run below.

### End to end

- Playwright: upload `shop_rules.md`, ask a gold question, open a citation; not found; a project with a cloud model shows the sentence of D-a and only passages; hostile passage shown as text; rule pack upload and deactivate; axe in light and dark. No existing picture baseline is changed without asking.

### Acceptance criteria (written on 2026-12-27, before any acceptance run)

Measured with `llama3.1:8b`, written to `docs/plan/reports/F35_answers.md`.

**Questions: 30.** 10 answerable (gold `q01` to `q10`) and 20 unanswerable (gold `n01` to `n03`, and 17 new ones close to the subject). The gold questions do not change. The 17 new ones are listed below, written on 2026-12-27 before any run on them. **The 30 questions are frozen (owner, 2026-12-27)** and are committed before the first run. The 7 extra questions of K2 are not used, because their results were seen; the 13 gold questions were seen in the same trial, so the 17 new ones are the unseen part and are also reported apart.

The 17 new unanswerable questions (`u01` to `u17`):

- `u01` which drill bit diameter do we use for M6 clearance holes
- `u02` how deep must blind holes be drilled
- `u03` what spindle speed do we use on the drill press
- `u04` how thick is the anodizing layer
- `u05` which color is used for powder coating
- `u06` what temperature does the powder coating oven run at
- `u07` what is the minimum distance between two holes in millimetres
- `u08` how much does anodizing cost per batch
- `u09` which alloy number is the aluminium sheet
- `u10` how many plates fit in one carton
- `u11` what flatness tolerance applies to a finished plate
- `u12` which supplier delivers the stainless steel
- `u13` for how many years are certificate sheets kept
- `u14` what air pressure do we use for bead blasting
- `u15` how often is the coolant replaced
- `u16` what is the weight limit of a carton
- `u17` which gloves must be worn when handling steel plate

**Runs: 2,** one with the `hashing` embedder and one with `nomic-embed-text`, on the final code and prompt. Each run must pass by itself.

| Measure | Pass mark, per run |
|---|---|
| Uncited sentences shown | 0 |
| Unanswerable questions with the outcome `not_found` | at least 18 of 20 |
| Answerable questions with the outcome `answered` that cite the passage with the expected phrase | at least 8 of 10 (accepted by the owner in chat, 2026-12-27) |
| Evaluation cases classified right, new against old intent list, same model | not fewer than before |

- `passages_only` counts as a miss in both groups.
- 8 passages are sent and at most 5 are shown without an answer. Fixed before the first run (owner, 2026-12-27); a change needs a new decision of the owner.
- A failed run is reported as failed. Questions, expected phrases and pass marks do not change after a run. When the code or the prompt changes after a run, both runs are done again and the report lists every run.
- Run 2 follows D-085: the repairs, and a confirmation set of ten questions (`c01` to `c10`) with a mark of its own. The questions and marks above are unchanged.

## 7. Definition of done

- Every test listed in section 6 passes; existing tests do not regress (collected test ids compared with `F34-done`).
- Surface rule: reachable from the API, the web app and the agent.
- Real acceptance: no CAD is touched, so no FreeCAD acceptance of its own; the existing FreeCAD tests run one part at a time. Windows is not verified (CH-1L).
- `ruff check .`, `ruff format --check .`, `tsc --noEmit` clean; `docs/openapi.json` and `apps/web/src/services/api-schema.ts` regenerated.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets and no passage text in logs; untrusted content stays data.
- ADR, CONTRACTS version, CODEMAP, PROGRESS (with evidence), user docs and known limits updated; committed. Pushes and the tag need the owner's approval.

## 8. Handoff

Closed on 2026-12-27 as built, **with the acceptance mark not met** (stopping rule of D-086).

**For later features**

- Path of a question: `classify_intent -> answer_question -> END`; also a refused plain question (`intent.look_up`) and a plain question that the model calls a change. Code: `agent_core/knowledge_answers.py`, `agent_core/graph/nodes/answer.py`; prompts `answer_question.v1`, `check_answer.v1`.
- Order of the checks: `is_local` first; then `refusal` (citations, numbers), `without_repeats`, `lacks_the_number`, the second look. An answer is text for the screen: no requirement, plan or later prompt reads it.
- Passages go to a local model only (D-a, D-084 point 2). Widening it, the 8 passages sent and the 5 shown need a new decision of the owner.
- An order to build something that cannot be built is refused by code for every reply of the model: `shape_problem`, `refused_build`, `refused_new_part` (`agent_core/requirements/shapes.py`). When an intent is added, look at all three.
- A small change of an intent description moves other requests: `q01` changed its intent that way. Run the 71 classification cases and the 30 questions after such a change.
- `POST /knowledge?wait=false` is a job (`knowledge_ingest`). The view of an assistant token always has `answer: null`.
- The default search is `nomic-embed-text` over Ollama; `CADSTUDIO_KNOWLEDGE_EMBEDDER=hashing` works offline.
- `scripts/f35_answers.py` has `RUN = 3`; there is no run 4 for these marks.

**Evidence:** Linux, FreeCAD 1.1.4; the numbers are in the ledger row of PROGRESS. FreeCAD parts: core 19, adapters 109 (1 skipped), drawings 126, API 49, flows 12. **Not run:** Windows, `freecad_gui`, paid models, live Onshape, PostgreSQL, CI. **Open issues:** F35-ANSWER-BESIDE, F35-UNRELATED-ITEM.

**Definition of done:** every point is met on Linux except the acceptance criteria of section 6, which were missed in all three runs. The owner decided to close on that basis (D-086).

### History of the build and the acceptance runs (moved from PROGRESS at closing)

- **Done, session 1 (backend):** `6a63a6c` the cited answer (validator, node, request view, message, rules for assistants); then the upload job (`?wait=false`, `indexing`), ADR D-084, contracts 1.46, OpenAPI and `api-schema.ts`.
- **Done, session 2 (web):** the Knowledge page, the answer card (live and in a reopened chat), user guide, known limits. Found and fixed on the way: `services/knowledge.py` could not be imported first (a circle made by the upload job).
- **Tests on this code:** without FreeCAD 3766 passed, 22 skipped, 3 expected failures, none of the skips or expected failures new (11 tests that open a FreeCAD window, 3 that need a paid cloud model, 8 others); Vitest 250 passed; Playwright 156 different tests passed (155 in the full run; one new test had a wrong expected file name, was corrected and passed with the 12 of its file). No picture baseline changed. ruff, format, `tsc`, OpenAPI clean. **Not run yet:** FreeCAD, a live model on the final code.
- **Acceptance runs, 2026-12-27: NOT PASSED** (`reports/F35_answers.md`, raw rows in `reports/F35_runs/`, measured commit `8121ed5`, each run made once). Both search methods: 0 uncited sentences (pass), 10 of 10 answerable (pass), **17 of 20 `not_found`, mark 18 (missed)**. Classification: 71 of 71 before, **70 of 71 after (missed)**.
  - `n01`, `n03`: `classify_intent` calls them `unsupported`, so the request is refused before the documents are searched. The trial did not show it, because it asked the answer step directly.
  - `u13` (for how many years are certificate sheets kept): answered with a true, cited sentence that does not answer the question. The check cannot see that (K5).
  - `unsupported_weather`: now read as a question about documents (K3 had seen it).
  - Seen in the answers, not measured by a mark: the same sentence is shown up to four times (`q10`, nomic), and some items do not belong to the question (`q05`, `q10`).
- **Repairs of D-085 built, 2026-12-27** (accepted by the owner: 1A, 2B on a condition, 3A; contracts 1.47). Tested with a scripted model only; no real model was called. The bracket of the owner's condition is refused with `unsupported_shape` when the model calls it a box, plate, cylinder, `unsupported`, a question, or is unsure (corrected: not when it is sure of `modify_parameter` or `inspect_document`, see D-086); that needed a code rule of its own (`refused_build`), see D-085 "As built".
  - Tests on this code, without FreeCAD, Ollama and paid models: 3844 passed, 20 skipped (11 open a FreeCAD window, 9 others: missing optional packages, no Onshape account, checks that do not apply), 3 expected failures, 0 failed. Vitest 250 passed, Playwright 156 passed, no picture baseline changed. ruff and format clean.
- **Acceptance run 2, 2026-12-27: NOT PASSED** (`reports/F35_answers.md`, commit `d2ff9aa`, each part made once, `llama3.1:8b` only). Run 1 stays listed as missed.
  - Marks met: 30 questions with `hashing` (0 uncited, 19 of 20 `not_found`, 9 of 10 answered) and with `nomic` (0 uncited, 18 of 20, 9 of 10); classification 71 before, 71 after.
  - **Mark missed: confirmation set, 7 of 10 `not_found` with both search methods (mark 9).** `c03`, `c06`, `c07`: true, cited sentences on the same subject that do not give what was asked. The second look (1A) let them through, and `u13` too with `nomic`.
  - **New since run 1:** `q01` (how far should a hole be from the edge of the plate) is classified `modify_parameter` and gets a clarification question instead of its answer, in both runs. The intent description changed in between (2B); that this is the cause is not proven.
  - 3A: no exact repeat is shown any more; `q07` and `c06` still show a part of a sentence beside the whole one, `q05` and `q10` (nomic) unrelated ones.
- **Repairs of D-086 built, 2026-12-27** (accepted by the owner: 1A with the bracket gap, 2A, 2B; contracts 1.48). Scripted model only; no real model was called. Details: D-086 "As built".
  - Tests on this code, without FreeCAD, Ollama and paid models: 3905 passed, 20 skipped, 3 expected failures, 0 failed. Vitest 251 passed, Playwright 156 passed, no picture baseline changed. ruff, format and `tsc` clean.
- **Acceptance run 3, 2026-12-27: one mark missed** (`reports/F35_answers.md`, measured code `5443b2b`, results `0e81276`, each part made once, `llama3.1:8b` only).
  - **Confirmation set `c11`-`c20`, mark at least 9 of 10 `not_found` per search method: `hashing` 8 of 10 (missed), `nomic-embed-text` 9 of 10 (met, with nothing to spare).** Wrongly answered: `c11` with both, `c12` with `hashing`.
  - Every other mark of run 3 is met, with both search methods: 0 uncited sentences, 19 of 20 `not_found`, 10 of 10 answered; classification 71 before, 71 after.
  - **The product default is `nomic-embed-text`** (`CADSTUDIO_KNOWLEDGE_EMBEDDER` is `ollama` when not set); `hashing` is the offline choice. In run 3 the default met every mark. In runs 1 and 2 it missed one each (17 of 20; 7 of 10). The acceptance asks for both methods, so it is not met.
  - **By the stopping rule of D-086, F35 closes as built (code `5443b2b`), with the acceptance mark not met.** Runs 1 and 2 were missed too. No mark was lowered and there is no run 4.
  - **How far the numbers can be trusted.** The confirmation questions were written knowing the earlier misses, so they are new to the model but not blind; the 30 questions had been seen since run 1. The first small trial (spec, K2: 10 of 10 unanswerable questions right) overstated the quality: it asked the answer step directly and skipped the real path, where the classification can refuse a question first (`n01`, `n03` in run 1).
  - Known limit: an answer can be true and cited and still not answer the question (`KNOWN_LIMITATIONS.md`).

## 9. Order, complexity and risks

Order: validator and node, then request view and message, then the upload job, then the Knowledge page, then the answer card, then the measurement and the full gate. Session 1 ends after the upload job.

| Risk | Handling |
|---|---|
| A sentence cites a real passage that does not say it | Number check, passage one click away, stated limit. |
| A small model ignores the citation format | `passages_only`. |
| A hostile document steers the answer | The answer is text on the screen only; it reaches no plan, value or later prompt. |
| Document text leaves the computer | The local check before the prompt, with a test (D-a). |
| The new intent disturbs others | Measured before and after (K3). |
| chromadb advisories (L-01) | Stays an optional extra; hashing works without it. |
