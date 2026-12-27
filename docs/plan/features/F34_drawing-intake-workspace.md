# F34 — Drawing-to-CAD workspace

| | |
|---|---|
| Phase | 8 Product surface |
| Milestone | M8 |
| Depends on | F25, F18, F16 |
| Spec depth | detailed |
| Branch | `feature/F34-drawing-intake-workspace` (from `main`) |
| Estimated size | M (2 sessions) |

> Detailed on 2026-12-25 from the code on `e56af7b`. **The owner approved the decisions of section 0.2 in chat on 2026-12-25. Built from 2026-12-27.** Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 0. What the code says today

### 0.1 Findings (read in the code; those marked *run* were reproduced on 2026-12-25)

| # | Finding | Consequence |
|---|---|---|
| N1 | *run* A person can confirm two different values for one role. `apply_confirmations` does not check it and `to_requirements` keeps the first: 120 and 80 both confirmed as `plate_length` gives `ready: true`, `plate_length = 120`, and 80 is dropped without a word. | A web card that lets a person choose the role makes this easy to hit. Fixed in the engine, not only in the card (step 1). |
| N2 | The gate stops after 8 rounds (`MAX_DRAWING_ROUNDS`). The scanned fixture needs the unit and then 7 decisions: 8 rounds if each click is sent. | The card collects decisions and sends them together. The limit does not change. |
| N3 | The request view has no drawing id; `drawing_confirmation.source` has only name, checksum, pages and unit. The job command loses `drawing_id` when the job resumes. | The card could not load the original. The request view gains `drawing_id`, kept in the message data (JSON, no migration). |
| N4 | A skewed image is straightened before OCR and the places are fractions of the straightened image. At 3 degrees a mark near the sheet's edge is off by about 3 % of the sheet height (computed), about two text heights. PDF places ignore `/Rotate` and the crop box, which a viewer applies. EXIF-rotated JPEGs are right (*run*). | Places are mapped back to the page as it is shown; where that is not possible no mark is drawn, and the card says so (step 1). |
| N5 | `retention_days` cannot be set through the API, and nothing in the app sets or purges `retain_until` (L-12, F55). There is no way to delete an uploaded drawing. | Decision D-c. |
| N6 | The plan card labels every `extracted` value "Extracted from your message". Since C19, `extracted` + `confirmed` comes only from a drawing. | New label (step 5). |
| N7 | Code guesses only the length and one diameter. On both fixtures 80.00 and 10.00 are read, but not assigned to width and thickness. | The card can assign a role to any item with a value; the API accepts it already (`field`). Unassigned values stay questions. |
| N8 | The card appears only after a request exists and the model has classified it. | Attaching only reads the file; the card comes after Send. |
| N9 | The scripted model of the Playwright server reads every request as the full flagship plate. | It needs an answer without dimensions for a request with a drawing, or the test would prove nothing. |
| N10 | OCR runs in a worker thread, which cannot be killed. | Cancel takes effect when the reading ends; the result is discarded. The UI says "Stopping". |

### 0.2 Decisions of the owner (approved in chat, 2026-12-25)

- **D-a. Upload answer.** `POST /drawings` keeps its 201 answer; `?wait=false` gives 202 with a job, and the web app uses that. The outline made 202 the default, which would break existing callers (rule 3).
- **D-b. CH-4 is not done before F34.** The new upload route has the same gap: the `Idempotency-Key` is saved after the work, so a crash or two calls at the same moment can store the drawing twice. Logged in PROGRESS (CH-4) and covered when CH-4 is fixed.
- **D-c. Retention.** `retain_until` is stored with each drawing when the project has `retention_days`, and a person can delete a drawing. The page does not say "keep until"; it says "Retention setting: N days (not deleted automatically yet)". Automatic deletion is F55.
- **D-d. New web dependency `pdfjs-dist`** (Apache-2.0), pinned to an exact version, in a lazy chunk. Conditions: eval and scripting off, no link following, `npm audit` and the `clean-install` job green.
  - Advisories read on 2026-12-25: CVE-2024-4367 (GHSA-wgrm-67xf-hhpq) is fixed in 4.2.67. A newer flaw of the same kind, CVE-2026-16633 (GHSA-hq66-cqwq-w95j, high), affects 5.6.83 up to but not including 6.2.108. **So the lowest allowed version is 6.2.108**; planned pin: 6.5.438, the newest on that day. Read the advisories again before the install.
  - In 6.5.438 the option `isEvalSupported` no longer exists, and no `eval` or `new Function` was found in its two main files. "Eval off" is therefore kept by the version and by a test, not by an option.

## 1. Goal

**Business objective.** Drawing-to-CAD works over the API (F25), but no user can reach it. Make the existing intake usable end to end in the browser without widening what it can read (mounting plates stay the only family until F42).

**User workflow.**

1. In chat, choose Attach → Drawing and pick a PDF, PNG or JPEG. A file chip shows "Reading…", then the number of values found, or why it failed.
2. The message field is filled with "Create a mounting plate from the attached drawing." if it is empty; the person can change it, then sends.
3. A confirmation card shows the drawing beside the values, each with its marked place, confidence and status.
4. If the sheet has no unit, the card asks for it first. Then the person confirms, edits or rejects each value that needs it, and may say what another value is (for example the width).
5. What is still missing becomes ordinary questions; then plan, approval, build and validation as today.

## 2. Read first

- `backend/app/services/drawings.py`, `backend/app/api/v1/drawings.py`
- `backend/app/jobs/runner.py`, `backend/app/services/agent_requests.py`
- `engineering/drawing_intake/` (`confirm.py`, `ocr.py`, `preprocess.py`, `extract.py`, `pdf_scan.py`)
- `agent_core/graph/nodes/drawing.py`
- `apps/web/src/features/chat/`, `apps/web/src/stores/chat.ts`, `apps/web/src/features/workspace/Projects.tsx`
- `tests/api/test_drawings_api.py`, `tests/e2e/web_backend.py`, `apps/web/playwright.freecad.config.ts`
- CONTRACTS C10, C11, C19 · ADR D-036 · `docs/plan/reports/F25_accuracy.md` · `DESIGN_SYSTEM.md`

## 3. Build

### Functional requirements

- Attach accepts PDF, PNG and JPEG within the existing limits (20 MiB, 40 MP). One drawing per message. The STEP and document entries stay disabled.
- Every value that is pending needs its own decision: confirm, edit or reject. There is no "confirm all" button. "Continue" is enabled when every pending value has a decision, and sends them together.
- Confirm is not offered for a value that is a conflict or has no number.
- A rejected value becomes missing and leads to a question, never a default.
- One role has one value. Two values for one role are refused by the engine, and the card shows it before sending.
- A refused decision shows the server's `notice` on the card, and the person's entries stay.
- Reloading the page or opening the conversation from the history shows the pending card again.
- Uploaded drawings are listed on the project page with name, date and status; a person can open or delete one. When the project has `retention_days`, the section says "Retention setting: N days (not deleted automatically yet)".

### Non-functional requirements

- No `extracted` value reaches a plan unconfirmed, proven in the browser, not only in API tests.
- Text read from a drawing is shown as plain text, never HTML. The PDF viewer runs no scripts, follows no links and loads nothing from outside.
- Usable by keyboard and at 390 px width; axe clean in light and dark.
- Chat start does not load the PDF viewer. The chunk size is measured and recorded.

### Step 1. Engine (`engineering/drawing_intake/`)

- `apply_confirmations`: after the decisions, two confirmed items with the same `field` and different values raise `INVALID_PARAMETERS` (`reason: duplicate_role`, both item ids). Equal values are allowed.
- Places: OCR boxes are turned back by the straightening angle, so they are fractions of the image as uploaded. PDF text boxes take the crop box and `/Rotate` into account.
- New field `places_shown: bool = True` on `DrawingInterpretation`; false for a scanned PDF whose page is rotated or whose image does not fill the page. Stored interpretations without the field still load.
- `python scripts/f25_accuracy.py` must give the same counts as today.

### Step 2. Backend: job, list, delete

- `POST /projects/{pid}/drawings?wait=false`: type (magic bytes), size and emptiness are checked at once; the file is stored; job kind `drawing_intake` (no request id) is queued; answer 202 `{job_id, drawing_id, status: "reading"}`. `Idempotency-Key` is accepted, with the file's checksum and name as the body.
- `backend/app/jobs/drawing_intake.py`, beside `drawing_build.py`: progress stages `read`, `save`; the interpretation is written to a temporary name and then renamed. If the reading fails, is cancelled or times out, no interpretation is saved and the stored file is removed; the job keeps the reason.
- `<art_id>.meta.json` beside each file: name, kind, checksum, size, uploaded at and by, job id, `retain_until`. Drawings from F25 have none: the list takes the name from the interpretation and the date from the file.
- `GET /projects/{pid}/drawings` (`limit`, `cursor`, newest first): `status` is `reading` or `ready`. A file whose job ended without an interpretation (server stopped in between) is `failed` and can be deleted.
- `DELETE /projects/{pid}/drawings/{drawing_id}` (`request.create`, the same right as upload; audit entry): removes the file, interpretation and metadata. `CONFLICT` while it is being read or a request still waits for its confirmation. A finished request keeps its values.
- The request view gains `drawing_id` (null without a drawing) and `drawing_deleted` (true when that drawing is no longer stored).
- The list answer carries the project's `retention_days` (null when not set).

### Step 3. Web: upload and chat

- `services/intake-api.ts`; `Composer.tsx`: file picker, chip with state, remove button, Send blocked while reading. Works with the desktop app's file picker (checked by hand on Linux).
- `stores/chat.ts`: sends `drawing_id`; handles `drawing_confirmation_required`; card from the live event and from the history; labels for the `confirm_drawing` step.

### Step 4. Web: the card (`features/intake/`)

- `model.ts`: pure state (draft per item, unit, duplicate roles, what may be sent). `ConfirmationCard.tsx`: values that need a decision first, the others folded under "Other values read". Reasons in plain words, for example "The diameter sign may be missing".
- An edit is typed in the sheet's unit, shown beside the field, and sent in mm.
- `SourceViewer.tsx`: image natively, PDF page 1 by pdf.js drawn on a canvas only (no annotation layer, so no links and no form scripts; `enableScripting` stays false); numbered marks; choosing a value moves to its mark and the other way round. Above 1 page: "Only page 1 was read." If the original cannot be shown, the values stay usable and the card says so.
- Below 900 px the drawing stands above the list.

### Step 5. Web: plan card and project page

- Label "Confirmed by you from the drawing" for `extracted` + `confirmed`. When the drawing was deleted after the request finished, the card also says "original deleted".
- Section "Uploaded drawings" on the project page, with empty, loading and error states and a confirmation before deleting.

### CAD integration tasks

- None new. The build path is the existing plate flow.

### Database changes

- None. Files stay file-based (F55 moves them behind the storage interface).

## 4. Out of scope (do not build)

- New part families, reading dimension lines, hole positions, other pages than page 1, vision model runs (F42).
- Automatic deletion and setting `retention_days` (F55). CH-4 (own chore).
- The question for hole layouts other than 4 holes (CHAT-HOLE-LAYOUT, Open issues): the acceptance uses the 4-hole plate.
- STEP and document attachments in chat. Reading PDFs in a separate process.

## 5. Contracts touched (one ADR, all additive)

Version: **the next free number**, taken when F34 is built. It is not fixed before the owner confirms the F33 warning (1.33).

- C10: job kind `drawing_intake`.
- C11: `?wait=false`, `Idempotency-Key` on upload, list and delete routes.
- C19: `drawing_id` and `drawing_deleted` in the request view, `places_shown`, places as shown on the page, the duplicate-role refusal, the stored metadata.

## 6. Tests required

### Unit

- Duplicate role refused (red first), equal values allowed; places for a 3-degree image, a rotated and a cropped PDF; old interpretations load; F25 accuracy unchanged.
- `retain_until` computed from `retention_days`, null without it.
- Vitest: card state (confirm, edit, reject, unit, duplicate, what may be sent), inch entry, composer states, history.

### Integration

- API: upload with `wait=false` → job → request → confirmations → plan on MockAdapter; the 201 path unchanged; failed, cancelled and interrupted reading leave no usable drawing; replayed key; list and delete by role; another project and another organization get `NOT_FOUND`; delete while waiting is `CONFLICT`; delete after the request finished gives `drawing_deleted: true` and keeps the values.
- Security: hostile file name and drawing text stay text; no path in any answer. In the browser, a PDF with a script, a form action and a link: nothing runs, nothing is opened, nothing outside is loaded. A test fails when the pinned `pdfjs-dist` is not exact or is below 6.2.108.

### End to end

- Playwright on the real API and MockAdapter, scripted model without dimensions: upload `flagship_plate.pdf`, decide every pending value, answer the questions, approve, see the revision. Also: continue is not possible with an undecided value and no plan exists; a rejected value becomes a question; reload with a pending card; keyboard only; 390, 1024 and 1280 px; axe in light and dark.
- **Real FreeCAD on Linux in the browser**, scripted model: `flagship_plate_scan.pdf`, unit mm, conflicts rejected, 80 set as width and 10 as thickness → validated revision of 120 x 80 x 10 mm with four 6 mm holes, inspected in a fresh process, 0 silent wrong values. This does not test a real language model; one run with the local Ollama model is recorded as an observation, not as a gate.
- Windows: not run (CH-1L, deferred by the owner).

### Acceptance criteria

- A user who never used the API reaches a validated plate revision from a scanned PDF in the browser, and every value on the plan card shows that the person confirmed or gave it.

## 7. Definition of done

- Every test listed in section 6 passes; existing tests do not regress (collected test ids compared with `F33-done`; the gate rules in PROGRESS → Environment facts apply).
- The capability is reachable from the API and the web app.
- Real acceptance on FreeCAD on Linux, inspected in a fresh process. MockAdapter results never count as acceptance. Windows is recorded as unverified.
- `ruff check .`, `ruff format --check .` and `tsc --noEmit` are clean; `docs/openapi.json` and `apps/web/src/services/api-schema.ts` are regenerated; `npm audit` has no finding and the CI job `clean-install` passes with `pdfjs-dist` in the lock file.
- DESIGN_SYSTEM section 12 checklist done, with screenshots.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets or drawing text in logs; untrusted content stays data.
- ADR, CONTRACTS (next free version), CODEMAP, PROGRESS (with evidence), API_SPECIFICATION, user docs and known limitations updated; committed and tagged.

## 8. Handoff

Unblocks F42. Facts (2026-12-27, Linux, FreeCAD 1.1.4):

- **Contracts 1.45, ADR D-083.** Job kind `drawing_intake`; upload `POST /drawings?wait=false`; list and delete; request view `drawing_id`, `drawing_deleted`; `places_shown`.
- **Code:** `backend/app/services/drawing_files.py` (files), `backend/app/jobs/drawing_intake.py` (job), `apps/web/src/features/intake/` (card, viewer, list), `apps/web/src/stores/attachment.ts`.
- **To give a value a new role (F42):** `PlateField` in `services/intake-api.ts`, `ROLES` and `FIELD_LABEL` in `features/intake/model.ts`, and the roles in `engineering/drawing_intake`.
- **pdf.js:** only the `legacy` build works in the desktop shell (Chromium 140). `PdfPage.tsx` is the only place that opens a PDF. Only the files in its `FILES` table can be loaded; a PDF that needs another standard font is drawn with a system font.
- **Sizes:** PDF chunk 501 kB (153 kB gzip), worker 1,233 kB, both lazy.
- **Reading time** (three runs after another, one process): PDF with text at most 0.03 s; scan 1.1 to 1.4 s; 200 dpi PNG about 1.0 s.
- **Scan fixture:** unit first, then 7 decisions, 2 of them conflicts (`70.000.00`, `10.00.00`).
- **Scripted model:** `tests/e2e/web_backend.py` finds no dimension in a text that names "attached drawing". With `--freecad <folder>` the CAD is real.
- **Local model, one observation, not a gate:** `llama3.1:8b` read "Create a mounting plate from the attached drawing." in 4.7 s, invented no value, and the three values that the sheet does not give were asked.

## 9. Complexity and risks

Estimated complexity: **M (2 sessions)**: steps 1 and 2 first, steps 3 to 5 and the acceptance second.

| Risk | Handling |
|---|---|
| pdf.js bundle size, or its worker does not start in the desktop app | Lazy chunk, measured; checked early in step 4. The values stay usable without the viewer. |
| Marks slightly off for PDF text (its boxes are estimates) | Marks are padded; the card always shows the text as read. |
| OCR slow on large scans, and it holds one of 2 workers | Job with a time limit; existing 40 MP cap. |
| A clean but wrong reading (a lost diameter sign read as a plain `6.00`) | Known F25 limit: every value with a role needs a person, who sees its place on the sheet. |
