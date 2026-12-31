# F59 — User interface: simpler screens in plain words

| | |
|---|---|
| Phase | 4 Interface |
| Status | **Done on 2026-12-31, all five sessions, all in `main`.** Closing summary: section 8. Session 1 of 5 is in `main` since 2026-12-30 at `4f68399` (pull request 21, tag `F59-session-1-done`). Session 2 is in `main` since 2026-12-30 at `923fbcb` (pull request 23, tag `F59-session-2-done`). Session 3 is built and the owner approved its pictures in chat on 2026-12-30; both browser tests on real FreeCAD passed on `3eb183e`; it is in `main` since 2026-12-30 at `b8c5cf8` (pull request 24, tag `F59-session-3-done`). F13-JOB-500 is fixed and in `main` since 2026-12-31 at `2ba17fd` (pull request 25, tag `F13-JOB-500-done`). Session 4 started on 2026-12-31: the owner approved its plan in chat (D-101); done on 2026-12-31 in `e31af1e`; the owner approved its pictures in chat on 2026-12-31; both browser tests on real FreeCAD passed on `e31af1e`; it is in `main` since 2026-12-31 at `de61e2a` (pull request 26, tag `F59-session-4-done`). Session 5, the last one, started on 2026-12-31: the owner approved its plan in chat (D-102); done on 2026-12-31 in `c4c0944` and `d611cd7`; the owner approved its pictures in chat on 2026-12-31; all tests on real FreeCAD without a window passed on `d611cd7`; it is in `main` since 2026-12-31 at `cb61fc5` (pull request 27, tag `F59-session-5-done`) |
| Depends on | F15, F16, F17, F18, F20, F27, F33, F34, F35, F36, F57, F58 |
| Spec depth | detailed |
| Branch | session 1: `feature/F59-session-1`, from `main` at `ad8fdab`; session 2: `feature/F59-session-2`, from `main` at `2ec0b81`; session 3: `feature/F59-session-3`, from `main` at `923fbcb`; session 4: `feature/F59-session-4`, from `main` at `2ba17fd`; session 5: `feature/F59-session-5`, from `main` at `de61e2a`; this plan was written on `docs/F59-USER-INTERFACE-plan` |
| Estimated size | L (5 small sessions) |
| Decisions | D-099 (look, details, what is left for later), D-100 (order), D-101 (session 4: workflow values, drawing checks, roles), D-102 (session 5: settings, privacy sentences, limits of the session) |

Written on 2026-12-30 after a read-only audit of the code at `1fa1e15`. No program and no test was run for it. **Seen** means read in the files or in a stored picture. **Expected** means a judgement that the session has to check.

## 1. Goal

A person who opens the app for the first time finds the way to a finished part without learning our technical words. The app keeps its look. It gets fewer words, clearer places and no dead ends.

**This is a simplification, not a replacement.** Every screen, function, color variable and font of today stays.

## 2. Rules for all five sessions

1. The current colors and fonts stay (D-099, point 1).
2. Operation names, ids and codes may move behind "Show details", on the plan card and elsewhere. They are moved, not removed (D-099, point 2).
3. **Always visible, never folded:** all values, assumed values, warnings, failed checks and the "does not certify" text.
4. No server change. If a session finds that it needs one, it stops and asks the owner.
5. No picture baseline is updated before the owner has looked at every new picture and has said yes (section 4).
6. Every session works through the checklist of `DESIGN_SYSTEM.md`, section 12: light and dark, 1280, 1024 and 390 px, keyboard only, contrast, empty, loading and error states. It updates `DESIGN_SYSTEM.md` where a rule changes.
7. Drawing previews stay images only (`<img>` from `data:`, D-058).
8. No Anthropic or Claude marks (D-008).
9. One session at a time. The next one starts only when the owner says so.

**Left for later features, no work in F59 (D-099, point 3):** the 3D view on the document page, "save as workflow", renaming or deleting a project, and one recents list across projects.

## 3. The five sessions

Paths are under `apps/web/src/`. The picture counts are the most that is expected to change, not a measurement.

| Session | Pictures expected to change, at most | From |
|---|---|---|
| 1 | 24 | `screenshots` 6, `screens-visual` 17, `chat-cards` 1 (whole conversation at 390 px) |
| 2 | 30 | `chat-cards` 15, `changes` 4, `artifacts` 10, `screenshots` 1 (the open panel shows its title; found on 2026-12-30) |
| 3 | 17, and 3 new ones | `screens-visual` 15: all but the 2 of the settings; `changes` 2 (`impact-dialog` shows who made the change; found on 2026-12-30). New, only after the owner has seen them: `jobs`, `job` and `project` at 390 px in light |
| 4 | 15 | `drawings`: `preview-warnings` 3, `export` 3, `wizard-4-views` 3, `editor` 6. The other 6 stay: `preview` 3 (the picture shows only the sheet) and `wizard-5-texts` 3. Counted from the code on 2026-12-31, before that 21. Renewed on 2026-12-31 after the owner approved them, with 14 new ones in `session4-pictures` |
| 5 | 3, and the 4 desktop references | `screens-visual` 2 (settings), `screenshots` 1 (`login-dark-1280`), `__desktop_parity__` 4 |

Some pictures change more than once: the project pages in sessions 1 and 3, the settings in 1 and 5, the whole conversation at 390 px in 1 and 2.

### Session 1: frame, navigation and home

- **Scope:** a clearer sidebar; the name of the project at the message box; the current page marked in the project links; an icon strip that also leads to the dashboard, the projects and the recents; home suggestions that do what they say; the panel button only where it makes sense. Also the fault F37-PARITY-BASELINE, only as far as section 5 says.
- **Screens:** frame, sidebar and top bar (`components/shell/`), home (`features/home/Home.tsx`), message box (`features/chat/Composer.tsx`), project links (`ProjectNav` in `features/workspace/`).
- **Tests expected to change:** the 24 pictures; `e2e/shell.spec.ts`, `e2e/screens.spec.ts`; `e2e/desktop-parity.spec.ts`, without any change to its 4 pictures.
- **Risks:** every full-page picture changes at once, so a mistake is easy to overlook. Keyboard paths, the drawer and the full-screen panel at 390 px can break.
- **Built on 2026-12-30.** 26 pictures changed, not 24: the message box is one line taller, so it also covers a little more of the card in `impact-plan-light` and `impact-plan-dark`. Added with the owner's yes: opening the home page no longer creates the project "My designs"; the first message, or the first attached drawing, does (`stores/chat.ts`).
- **Checked on real FreeCAD on 2026-12-30,** by the owner on this machine, on commit `69cd9e6`: the two browser tests, plate drawing (1 passed, 22 s) and scanned drawing (1 passed, 12 s); no changed files, database unchanged. Not verified: Windows and the FreeCAD window tests. Details: `PROGRESS.md`, Work in progress.

### Session 2: chat and result panel

- **Scope:** a shorter plan card with the steps in plain words and the codes behind "Show details"; a plainer name for "Artifacts"; simpler checks, without the same table twice.
- **Screens:** all chat cards (`features/chat/`), the impact report (`features/changes/`), the drawing values card (`features/intake/`), the five tabs of the right panel (`features/artifacts/`).
- **Tests expected to change:** the 30 pictures; the unit and browser tests of chat, changes, artifacts and intake; 6 of the 8 pictures of the build map, which are copies; the desktop tests that click buttons by their text (`tests/desktop/`).
- **Risks:** the highest of the five. If too much is folded, a person may approve a plan without reading it. Rule 3 is tested on the closed card: values, assumed values, warnings, failed checks and the "does not certify" text are visible without a click.
- **Built on 2026-12-30.** 26 pictures changed, not 30: the 4 of the question card and of the dialog for a high risk stay. Exactly these 26 were renewed after the owner had looked at them: `chat-cards` 11, `changes` 4, `artifacts` 10, `screenshots` 1. No tolerance was changed, and the desktop tests needed no change.
- **What may be folded:** a value under a step folds only if the exact words of the server's sentence say it (`features/chat/step-values.ts`, checked with real sentences of the server). Everything else stays visible, such as a pocket depth or a fillet radius.
- **Added with the owner's yes:** unsent text is kept in memory for each person and conversation until sign-out or a reload; the Checks tab always says "Geometric checks only. This does not certify the design.", also when the server sends no such text. Left open: F59-SKETCH-VALUES (`PROGRESS.md`).
- **Checked on real FreeCAD on 2026-12-30,** by the owner on this machine, on commit `c8458d6`: the two browser tests, plate drawing (1 passed, 21 s) and scanned drawing (1 passed, 12 s); no changed files, database unchanged. Not verified for F59: Windows and the FreeCAD window tests. Details: `PROGRESS.md`, Work in progress.

### Session 3: projects, documents, jobs and activity

- **Scope:** jobs shown by the title of their request, with a link to the conversation; names of people instead of user ids; the document page in the order of what people do most.
- **Screens:** dashboard, projects, project, document, jobs, job, activity (`features/workspace/`), the export panel (`features/conversion/`).
- **Tests expected to change:** the 17 pictures; `e2e/screens.spec.ts`, `e2e/screens-visual.spec.ts`, `e2e/conversion.spec.ts`, `e2e/changes.spec.ts`.
- **Risks:** the app loads at most 200 requests of a project. They are an arbitrary part, not the newest, because the server sorts by random ids (F13-LIST-500), so any job may have no title and no link; it then needs an honest fallback. Names are available only for members of the organization that is loaded; other ids stay ids. Export, rollback and import must stay easy to find.
- **Built on 2026-12-30.** 15 pictures changed, not 17: the 2 of the project list stay. Exactly these 15 were renewed after the owner had looked at them (`screens-visual` 13, `changes` 2), and 3 are new (`jobs`, `job`, `project` at 390 px in light). No tolerance was changed. `e2e/conversion.spec.ts` needed no change; `process-left.test.tsx` did.
- **Order of the document page:** current revision with "Geometric checks only. This does not certify the design.", the "Geometry only" note, Export, all revisions, Compare. A drawing keeps its sheet first.
- **What may be folded here:** ids, hashes, codes, the raw log and the reference number of an error. An event, a value or a person that the app does not know stays visible.
- **Fallbacks:** a job without a readable request is called "Request from <date>" and has no link; a person who is not in the member list is "Unknown person (usr_…)"; an activity list that was read only in part says that it is not complete; 500 jobs or more: the page says that the server lists no more.
- **Added:** `Composer.tsx` shares the name of the CAD system, `services/api.ts` loads further pages. Mended on the way: F18-DASHBOARD-RACE and F18-JOBS-PICTURE. Recorded there, not fixed in this session: F13-JOB-500 (fixed on its own branch; in `main` since 2026-12-31 at `2ba17fd`, pull request 25, tag `F13-JOB-500-done`) and F13-LIST-500 (`PROGRESS.md`).
- **Checked on real FreeCAD on 2026-12-30,** by the owner on this machine, on commit `3eb183e`: the two browser tests, plate drawing (1 passed, 22 s) and scanned drawing (1 passed, 13 s); no changed files, database unchanged. Not verified for F59: Windows and the FreeCAD window tests. Details: `PROGRESS.md`, Work in progress.

### Session 4: drawings, knowledge, workflows and batches

- **Scope:** the same page style as in session 3; plain titles for warnings, with the code in the details; a workflow text that promises only what exists.
- **Screens:** drawing sheet and export, drawing wizard, drawing editor (`features/drawings/`), knowledge and rule packs (`features/knowledge/`), workflows and batches (`features/automation/`).
- **Started on 2026-12-31.** The owner approved the plan in chat; the answers are in D-101.
- **Tests expected to change:** 15 of the 21 pictures and none of the build map, which copies only `preview`; the unit and browser tests of drawings, knowledge and automation. New pictures for screens that had none: 14, approved by the owner.
- **Risks:** the drawing editor is sensitive to layout changes, because its frames lie exactly over the picture. Rule 7 must hold.
- **Built on 2026-12-31:** `features/drawings/names.ts` (plain names) and `features/automation/PlanReview.tsx` (values, ticks, steps, limits) are new. One older test changed: `e2e/automation.spec.ts` ticks the four assumed values. `automation/model.test.ts` did not have to change, because batches still use the defaults.
- **Kept because older tests ask for it:** "Show ids" as a line of its own, the word "Indexing" (now explained), the raw id after "Hole 9", and "Read what it lacks before you download it."
- **Names:** a check or a dimension with an id that the app does not know keeps its raw id visible.
- **Exports:** what a format lacks is said only with the texts that the server sends, and nothing stronger is claimed than the tests establish.
- **Changed behavior (D-101):** a blank workflow field is sent as blank and comes back as "Assumed". An automatic low-risk run with a blank field therefore asks for approval now. Pull request 26 says so.
- **Checked on real FreeCAD on 2026-12-31,** by the owner on this machine, on commit `e31af1e`: the two browser tests, plate drawing (1 passed, 22 s) and scanned drawing (1 passed, 13 s); no changed files, database unchanged. Not verified for F59: PostgreSQL, Windows and the FreeCAD window tests. Details: `PROGRESS.md`, Work in progress.

### Session 5: settings, sign-in, desktop and the final check

- **Scope:** everyday settings first, technical ones under "Advanced"; desktop texts that match the web app; a walk through the app as a first-time user; the full test run of the feature.
- **Screens:** settings (6 tabs), sign-in, create account (`features/auth/`), the status strip and the "Cannot reach the server" page of the desktop window (`apps/desktop/window.py`).
- **Tests expected to change:** the 3 pictures and the 4 desktop references; `e2e/desktop-parity.spec.ts`, `tests/desktop/`.
- **Risks:** the main desktop test needs a real FreeCAD, which the owner starts. The installer and the pairing screen belong to F51 and stay out.
- **Built on 2026-12-31:** five tabs, with the technical parts under Advanced (D-102). Two extra fixes: the new batch page and the sidebar. A new consent text for cloud models, with its evidence in `tests/api/test_cloud_text.py`. F59-NEXT-PERSON is a commit of its own (`d611cd7`) that can be reverted alone.
- **Checked on real FreeCAD on 2026-12-31,** by the owner on this machine, on commit `d611cd7`: the two browser tests, plate drawing (1 passed, 22 s) and scanned drawing (1 passed, 13 s); the desktop flagship (1 passed, 6 s); the other tests without a window in 17 parts (673 passed, 1 known skip); no changed files, database unchanged. Not verified for F59: PostgreSQL, Windows and the FreeCAD window tests. Details: `PROGRESS.md`, Work in progress.

## 4. Known facts

**Pictures**

- **The home pictures were out of date until session 1** renewed them on 2026-12-30. The wide ones (1280 px) came from F16, before F18 added "Dashboard" and "All projects" to the sidebar. They also lacked the attach button and the chips in the message box. Seen in `shell-panel-light-1280.png` and `shell-dark-1280.png`. The phone picture `shell-light-390.png` does show the attach button and the chips.
- **They passed because of the 1% tolerance** (`maxDiffPixelRatio: 0.01` in `apps/web/playwright.config.ts`): the difference is smaller than 1% of the picture. The five panel tabs have their own tolerance of 3%.
- **The tolerance stays unchanged.** A green picture test is therefore no proof that a small change is right or that a picture is current.
- **The owner looks at every new picture personally before any baseline is updated.**
- **The session asks the owner before updating any baseline,** every time, and names the files.
- `login-dark-1280.png` shows the sign-in page since session 5. Before, it was the same file, byte for byte, as `shell-dark-1280.png`, because the test was still signed in when it opened `/login`. Now the test never signs in, and it checks the address, the heading and the password field before it takes the picture.
- `e2e/desktop-parity.spec.ts` wrote over its 4 tracked pictures at every run of `npm run e2e` (F37-PARITY-BASELINE). Since session 1 a normal run leaves them alone; only `CADSTUDIO_UPDATE_PARITY=1` writes them, and only with the owner's yes.
- There are 108 compared pictures (73 before session 3, 76 after it, 14 new in session 4, 18 new in session 5) and 4 desktop references. These have none: the drawing values card, the answer card, the lists of workflows and batches, the new batch page, the import dialog, wizard steps 1, 2, 3 and 6, and the status strip and error page of the desktop window.
- The two `jobs` pictures showed how long a waiting job had run until now, so they differed a little at every run. Since session 3 the clock stands still in these tests.
- The build map copies 8 of the pictures; its test fails when they are stale. `python scripts/gen_build_map.py` renews them.

**Data**

- A job carries the id of its request, and the request list has the title and the conversation. Titles and links for jobs need no server change.
- "Save as workflow" has a server route, but it needs a mapping of parameters. That is why it is a feature of its own.

## 5. Small faults and dead ends

The first six were seen in the code at `1fa1e15`; the two for session 2 were found in session 1. All are mended: the three of session 1, the two of session 2 and the one of session 3 on 2026-12-30, the two of session 4 on 2026-12-31.

| Fault | Where | Session | What the session does |
|---|---|---|---|
| **Mended.** The serif weight 500 is used but not loaded; only 400 and 600 are, so the browser draws 400 | `styles/shell.css` (`.wordmark`), `features/workspace/workspace.css` (`.page__title`), `main.tsx` | 1 | Use a weight that is loaded. With 400 nothing changes on the screen; no font is added |
| **Mended:** it opens the import of the current project; without a project it leads to the project list, which says so, and it never creates one. "Open a STEP file" on the home page only types that text into the message box. The attach menu says "STEP file (not available yet)", although the import exists on the project page | `features/home/Home.tsx`, `features/chat/Composer.tsx` | 1 | Lead to the real import, or do not offer it there |
| **Mended.** F37-PARITY-BASELINE: the test overwrites its 4 tracked pictures at every run of `npm run e2e` | `apps/web/e2e/desktop-parity.spec.ts`, `apps/web/e2e/__desktop_parity__/` | 1 | **Only this:** the test stops overwriting tracked pictures. No picture is changed and no baseline is updated. If that needs more, session 1 stops and asks the owner |
| **Mended.** At 390 px "Not measured" in the validation table is cut off at the right edge ("Not measure"). It was so before session 1. Rule 3 asks for failed and missing checks to be readable | `features/chat/ValidationCard.tsx`, `features/chat/chat.css` | 2 | The whole word is readable at 390 px, without scrolling sideways; checked by a test |
| **Mended.** Choosing "STEP file" in the attach menu leaves the chat, and text that was typed but not sent is lost | `features/chat/Composer.tsx` | 2 (suggested; it may be done later) | Keep the text and put it back when the person returns. Session 2 is suggested because it works on the message box anyway |
| **Mended.** A job has no link to its conversation | `features/workspace/Jobs.tsx` (open issue of F18) | 3 | Link through the request list; an honest fallback for older jobs |
| **Mended.** The class `.sheet` is defined twice with different spacing (8 and 16 px). In the build the later rule wins everywhere: the drawing page has its 16 px, and the drawing values card has 16 instead of 8 px (read in the build of 2026-12-31) | `features/intake/intake.css`, `features/drawings/drawings.css` | 4 | The outer class of the viewer for uploaded drawings gets a name of its own with 8 px; the drawing page keeps `.sheet`. The inner name `sheet__image` stays, a desktop test uses it. Check the drawing values card and the drawing page |
| **Mended.** The empty workflow list says "Finish a request in a chat, then save it as a workflow", but no such button exists. The same promise stands in a second place: "New batch" without a workflow says "Save a workflow first" | `features/automation/Workflows.tsx`, `features/automation/Batches.tsx` | 4 | Say only what is possible, such as importing a file. The button itself is a later feature |

## 6. Read first, in every session

- This file, D-099, D-100 and `docs/plan/DESIGN_SYSTEM.md`
- `apps/web/src/styles/tokens.css` and the screens of the session
- The tests named in the session

## 7. Done when

**Each session**

- [x] Its scope is built and its faults of section 5 are mended
- [x] Rule 3 is checked by a test wherever something was folded
- [x] Type check, unit and browser tests pass; the Python tests without FreeCAD pass
- [x] The owner has looked at every new picture and has said yes before a baseline was updated
- [x] No server file changed; no database changed
- [x] `DESIGN_SYSTEM.md`, CODEMAP, PROGRESS and the build map are up to date

**The feature**

- [x] All five sessions are done and the walk of session 5 found no dead end
- [x] The full test run has passed, with the parts that need FreeCAD started by the owner. The FreeCAD window tests, PostgreSQL and Windows are not part of it; they are not verified

## 8. Closing summary (2026-12-31)

All five sessions are done. Every screen, function, color variable and font stayed; the screens have fewer and plainer words, clearer places and no dead end that the final walk could find.

| Session | What people get | In `main` |
|---|---|---|
| 1 Frame, navigation, home | Clearer navigation, a real way to the STEP import, no project made silently | `4f68399` |
| 2 Chat and result panel | Plain cards, "Result" instead of "Artifacts", unsent text is kept, "Not measured" readable on a phone | `923fbcb` |
| 3 Projects, documents, jobs, activity | Jobs named by their request and linked to the conversation, the current revision first, events in words | `b8c5cf8` |
| 4 Drawings, knowledge, workflows, batches | Plain names for warnings and checks, limits in sight, every assumed value ticked before a run | `de61e2a` |
| 5 Settings, sign-in, desktop, final check | Five settings tabs, honest sentences about where request text goes, a new consent text, nothing of the last person after a sign-out in the places that are tested | `cb61fc5` |

- **Tests, simulated CAD:** web unit tests 269 before F59, 554 now; browser tests 156 before, 276 now. All passed on this machine.
- **Pictures:** 108 compared pictures (73 before session 3) and 4 desktop references. The owner looked at every new one before it was written. No tolerance changed.
- **Limits kept:** the five sessions changed no server file, database, contract or dependency.
- **Real FreeCAD:** both browser tests passed in every session. The desktop flagship and the other tests without a window ran in session 5 only, on `d611cd7`: all passed, 1 known skip.
- **Not verified:** PostgreSQL, Windows and the FreeCAD window tests.
- **Still open** (rows in `PROGRESS.md`, Open issues): medium: F59-CONTRAST, F59-CONSENT-TEXT-VERSION (before others use the app with cloud models), F59-SKETCH-VALUES. Small or low: F59-SIGNIN-FLASH, F59-CODES-LEFT, F59-TOAST-LEFT, F59-LAST-PROJECT, F16-RELOAD-SIGNOUT, F16-ANSWERED-CARD, F13-LIST-500. Two technical texts are only listed in Work in progress there: the busy-port notice and the preview mesh sentence.
- **Later features:** a "Save as workflow" button needs a mapping of parameters. A batch cannot mark default values without a server change.
