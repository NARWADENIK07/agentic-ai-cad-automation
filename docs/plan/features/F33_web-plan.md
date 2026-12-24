# F33 Step 7: drawings on the web

Status: **plan accepted by the owner (2026-12-23), with the eight changes built into this text. Steps 1 to 4 are approved to build;** steps 5 and 6 each wait for the owner. New code goes in `apps/web/src/features/drawings/`. No new dependencies.

## Decisions, accepted by the owner (2026-12-23)
- **A. View frames.** `GET /sheet` gets the view sizes, so the editor can draw frames and check overlap. They come from the stored report, so a stale drawing has them too.
- **B. Drawings of a part.** The document list gets the source part of each drawing.
- A and B only add fields: contracts 1.26, one ADR, tests. Everything else uses the routes already built.
- **C. Projection symbol.** The wizard shows the projection as text (`First-angle`); the graphic symbol stays open (F33-SYMBOL).

## 1. Screens
All API paths start with `/api/v1/projects/{id}/documents/{name}`.

**Drawing options** (wizard steps 1 to 3)
- Opens from "Create drawing" on a part's page; engineer and above. Calls `GET /drawing-options`, again when the revision, standard or sheet changes.
- Steps: part revision; standard and projection (ISO suggests first-angle, ASME allows only third-angle); sheet and scale.
- Shows the part's size, the scale that fits, and a warning when there are more holes than `holes_dimensioned_max` (32, D-059) or the measurement left some out.

**Create wizard** (steps 4 to 6)
- Views: front, top, left and isometric are checked. Proposed sections and details are listed with their reason, unchecked. One that needs input names what is missing and cannot be checked.
- Title block: required fields are marked. General tolerance has `Not specified` as a visible choice. Then notes, a summary, and Create.
- Create calls `POST /drawing-sheets` with an `Idempotency-Key`, so a double click makes one drawing. Progress comes from the existing job stream, step by step, with Cancel.
- When it fails, the server's message is shown in full and the entries are kept.
- **The options cannot be read:** on 429 the page says "Other parts are being measured right now" and on 504 "Measuring the part took too long and was stopped", each with a Retry button; entries are kept. No automatic retry.
- **A part the server refuses to draw** (more than one solid, no measured size, an adapter that cannot draw) shows the server's own reason and no Create button. The page never guesses a reason.

**Sheet preview** (the document page when the document is a drawing)
- Calls `GET /sheet`, then the preview. Zoom, pan and fit.
- Stale flag at the top: "The part changed after this drawing was made" or "The part no longer exists", with a link to the part.
- All warnings are visible, not folded away. Checks: failed and warning first, then not measured, then passed, with expected and measured values.
- Tables: dimensions with their source (measured, feature parameter, derived), what was skipped and why, empty title block fields.
- History, compare and rollback stay as they are. An old revision is read-only.

**Layout edit** (engineer and above, current revision only)
- Drag a view frame with a 5 mm snap, or type x and y. Also: "let the app place it", scale, show or hide views, title fields, notes.
- Overlap and outside-the-sheet are marked before Apply (needs A). After a scale change only the server can judge, and the page says so.
- Apply calls `PUT /layout` with `base_revision_id` and only what changed. It lists the changes first, then makes a new revision.
- **At 390 px** there is no dragging: a frame would be too small to place with a finger. The page shows the preview with its frames, fitted to the width, and below it the number fields (x and y per view), scale, views, title fields and notes, one under the other. Everything can be done with the fields. Apply stays at the end of the page.
- A 409 says someone else changed the drawing, keeps the edits and offers to load the new revision. `DIMENSIONS_REGROUPED` and the views placed again are shown.

**Export**
- PDF, SVG, DXF, FCStd. Calls `POST /export`, then fetches the bytes from its `download_url` with `requestBytes` and saves them as a file. Nothing is opened in a tab, an SVG least of all: it would run with the app's own origin.
- Before the download: what the format leaves out and every warning (`DXF_OMITS_TITLE_BLOCK`, `DRAWING_SOURCE_CHANGED` and so on). A stale drawing can be exported, with the warning.

## 2. How the preview is loaded
- The route needs `artifact.download`. An `<img src>` cannot send the sign-in token, so the page fetches the bytes with the existing `requestBytes`, as the 3D viewer does.
- The SHA-256 of the bytes is computed in the page and compared with `X-Preview-Sha256`. If they differ, nothing is shown. **This finds bytes damaged on the way. It does not protect against a lying server:** the same server sends the file and the checksum. Where the browser cannot compute it (a page without HTTPS that is not on this computer), the image is shown with a note that it was not checked.
- **Required by the owner:** the preview is shown only in an `<img>` from a `data:` address, never as inline SVG, `<object>` or `<iframe>`. A browser runs no script and loads no outside file inside an `<img>`. Never `innerHTML`.
- **The CSP does not cover this path.** The route's `default-src 'none'; sandbox` works when the address is opened directly, but not on bytes the page fetched. The `<img>` is the protection.
- Why `data:` and not `blob:`: a `blob:` image opened in a new tab runs with the app's own origin; a `data:` one does not.
- The frames of the editor are the app's own elements on top of the image. Texts from the drawing are shown as plain text by React.

## 3. Accessibility
- Every field has a visible label, with its error linked to it. Icon buttons have names. Steps are announced, and focus moves to the step title.
- Preview: arrow keys pan, plus and minus zoom, F fits, with buttons for the same. Its text alternative names the sheet, scale, projection and views.
- Layout: each frame is focusable; arrow keys move 5 mm, Shift and arrow 1 mm, Escape undoes. The x and y fields do everything dragging does.
- Progress, warnings and errors are announced. State is never shown by colour alone. Reduced motion is respected.

## 4. Tests
- **Vitest, per component:** wizard steps and the exact body sent; projection per standard; proposals that need input; snap, keyboard and number entry; overlap; only changed fields sent; 409 keeps the edits; stale, warnings and checks; export warnings.
- **Vitest, roles:** all five roles. Engineer, admin and owner can create and edit; reviewer and viewer can only read.
- **Vitest, options:** the 429 and the 504 message with a working Retry; a refused part shows the server's reason and nothing else.
- **Vitest and Playwright, export:** the file is saved as a download; no tab opens and no page navigates to an SVG.
- **Vitest, security:** script text in titles and notes stays text; the preview is only an `<img>`; a wrong checksum shows nothing.
- **Playwright on the real API, mock CAD adapter:** create, preview, move a view by mouse and by keyboard, apply, export and check the PDF; part changed, stale shown; 409; viewer role.
- **Playwright, required by the owner:** a drawing with markup (script, event handler, outside link) in its title and in a note is created and shown; the test proves that nothing runs and nothing is requested. A second test serves a preview file with a live script inside, because our own SVG writer escapes such text.
- **axe** on every screen, light and dark (`@axe-core/playwright` 4.14.1, already installed).
- **Screenshots for you:** wizard, preview, editor and export at 1280 and 390 px, light and dark, in `output/f33_web/`. They become baselines only after you accept them.
- **One real FreeCAD run** of the flow, with pictures: the mock adapter does not prove a real drawing.

## 5. Order
Each step ends with tests, a commit and `/checkpoint`. Push only the F33 branch.
1. **Built, 2026-12-23.** First run of the existing Playwright suite; A and B with ADR D-058 and contracts 1.26.
2. **Built, 2026-12-23; pictures accepted by the owner (2026-12-23), no baselines yet.** The Playwright test server learns drawings. Sheet preview: safe loading, stale flag, warnings, checks, tables; type chip and part links. **Stop: the owner looks at a screenshot of the preview (stale flag, warnings, checks) in `output/f33_web/` and at the security test results.**
3. **Built, 2026-12-23** (approved by the owner that day). Export menu on the drawing page: `DrawingExport.tsx`. The server makes the file and says what it lacks; then there is a Download button. Pictures in `output/f33_web/export-*`; accepted by the owner (2026-12-24) with the wording fixes of D-064; no baselines.
4. **Built, 2026-12-24** (approved by the owner that day). Drawing options and create wizard with progress, at `/projects/{id}/documents/{part}/drawing/new`. Accepted by the owner (2026-12-24) with the wording fixes of D-064; no baselines.
5. **Built, 2026-12-24** (approved by the owner that day). Layout editor at `/projects/{id}/documents/{drawing}/drawing/edit`. **Stop: you look at the pictures** (`output/f33_web/editor-*`).
6. Full Playwright flow, axe, the FreeCAD run, all pictures. **Stop: you look.** Then baselines, user guide, and the full gate.

**Estimate: 4 sessions.** Steps 1 and 2; steps 3 and 4; step 5; step 6. Playwright needs memory, so I ask you first when less than 3 GB is available.

## Not included
The graphic projection symbol, dragging single dimensions, several sheets, CH-2, CH-4, CH-5, `/finish-feature`.
