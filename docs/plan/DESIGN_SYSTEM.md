# DESIGN_SYSTEM — a Claude-style interface for CAD work

The interface should feel like the Claude app: calm, warm, conversation-first, generous whitespace, serif prose, and a side panel that opens to show the thing being made. This file specifies the visual language. It does not use Anthropic's name, logo, sparkle mark, mascot or proprietary fonts. The product has its own name and logomark. Values below approximate the feel; they are not copied from Anthropic assets.

Read this file before any UI feature (F15–F18, F20).

## 1. Principles

1. **Conversation first.** The center column is the product. Everything else supports it.
2. **The artifact is the star.** In Claude, documents and code open beside the chat. Here the model, feature tree, validation and files open in the right panel.
3. **Quiet chrome.** Hairline borders, no heavy shadows, no gradients, one accent color.
4. **Show the work, collapsed.** Operations the agent ran appear as one collapsed row that expands on demand.
5. **Trust cues are part of the design.** Every value shows where it came from. Anything assumed is visibly different and blocks approval until confirmed.
6. **Plain language.** Sentence case, active verbs, units always shown.

## 2. Tokens

All colors are CSS variables. Light is default; dark follows `prefers-color-scheme` with a manual toggle stored in a user setting.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#FAF9F5` | `#262624` | App background |
| `--bg-sidebar` | `#F0EEE6` | `#1F1E1D` | Sidebar |
| `--surface` | `#FFFFFF` | `#30302E` | Composer, cards, panels |
| `--surface-sunken` | `#F5F4ED` | `#2B2B29` | User message bubble, code, tables |
| `--text` | `#141413` | `#FAF9F5` | Primary text |
| `--text-muted` | `#5E5D59` | `#C2C0B6` | Secondary text (passes AA) |
| `--text-faint` | `#87867F` | `#9C9A92` | Placeholders and disabled only (fails AA for small text) |
| `--border` | `rgba(20,20,19,.12)` | `rgba(250,249,245,.12)` | Hairlines |
| `--accent` | `#D97757` | `#D97757` | Focus ring, icons, active indicators |
| `--accent-strong` | `#B85A38` | `#D97757` | Primary button fill |
| `--on-accent` | `#FFFFFF` | `#141413` | Text on primary button |
| `--accent-soft` | `#F7E6DE` | `#41302A` | Selected rows, chips |
| `--success` | `#3F7A4C` | `#7FBF8E` | Passed checks |
| `--warning` | `#9A6A12` | `#E0B35A` | Assumptions, warnings |
| `--danger` | `#A8322D` | `#E58B84` | Failed checks, destructive actions |

Verify contrast with a checker when implementing. Targets: body text ≥ 4.5:1, large text and icons ≥ 3:1.

Shape and spacing:

- Spacing on a 4 px grid: 4, 8, 12, 16, 24, 32, 48, 64.
- Radius: composer 24 px, cards and panels 16 px, buttons and inputs 10 px, chips 999 px, code blocks 12 px.
- Shadow: only the composer and menus. `0 2px 12px rgba(20,20,19,.06)` plus a hairline border.
- Conversation column: max width 768 px, centered, 24 px side padding.
- Artifact panel: default 45% of the window, minimum 380 px, resizable by drag handle.
- Sidebar: 280 px, collapsible to 0 (icon button); a 56 px icon strip from 900 to 1199 px.

## 3. Typography

| Role | Family | Notes |
|---|---|---|
| Assistant prose, page titles, empty-state greeting | Serif: `Source Serif 4` | 17/1.65 body, 28/1.25 greeting |
| UI chrome, user messages, buttons, labels | Sans: `Inter` | 14/1.5 UI, 15/1.6 user message |
| Parameters, code, file names, IDs | Mono: `JetBrains Mono` | 13/1.5 |

Self-host fonts with `@fontsource` packages so the desktop app works offline. Provide full fallback stacks (`Georgia, serif` / `system-ui, sans-serif` / `ui-monospace, monospace`). Scale: 12, 13, 14, 15, 17, 20, 24, 28. Limit prose to about 70 characters per line. Use weight 400 and 500 only; 600 for the greeting at most. The serif is loaded in 400 and 600 only, so page titles, dialog titles and the word mark use 400 (F59).

## 4. Layout

```
┌─────────────┬────────────────────────────────────┬──────────────────────────┐
│ Sidebar     │ Conversation (max 768 px)          │ Artifact panel           │
│             │                                    │ Preview│Tree│Checks│Files │
│ ＋ New      │  ┌ user message (sunken bubble) ┐  │ ┌──────────────────────┐ │
│ Projects    │  └──────────────────────────────┘  │ │                      │ │
│  ▸ Bracket  │  Assistant prose in serif…         │ │   3D viewer          │ │
│  ▸ Plate    │                                    │ │                      │ │
│ Recents     │  ▸ 4 steps done · 2.1 s            │ │                      │ │
│  Plate 120… │                                    │ └──────────────────────┘ │
│             │  ┌ Plan ────────────────────────┐  │  120.00 × 80.00 × 10.00  │
│             │  │ 1 Sketch  2 Pad  3 Holes     │  │  mm · valid solid        │
│ ───────     │  │ [Approve and run]  [Edit]    │  │                          │
│ ⚙ Settings  │  └──────────────────────────────┘  │                          │
│ 👤 Account  │  ┌ Composer ────────────────────┐  │                          │
│             │  │ Describe a part or a change… │  │                          │
│             │  │ ＋  FreeCAD ● connected   ➤ │  │                          │
│             │  └──────────────────────────────┘  │                          │
└─────────────┴────────────────────────────────────┴──────────────────────────┘
```

- Empty state: serif greeting centered, composer centered below it, three suggestion chips ("Create a mounting plate", "Open a STEP file", "Change a hole diameter"). After the first message the composer docks to the bottom. A suggestion does what it says: "Open a STEP file" opens the import; the other two fill the composer (F59).
- The artifact panel opens when there is something to show and closes with Esc or its close button. It never opens over the conversation on wide screens. The panel and its button exist only on the home page and in a conversation (F59).
- Messages are left-aligned. User messages sit in a sunken rounded bubble. Assistant messages have no bubble and no avatar.

## 5. Components

| Component | Behavior |
|---|---|
| Sidebar | New chat button, project list, recents, settings, account. Only the page that is open uses `--accent-soft`; the project that new work goes to has a small accent dot and the hidden words "current project". The list of chats names its project ("Recent chats in Plates"). Links inside a project mark the open page with an accent underline and `aria-current` (F59). |
| Composer | First line: "Project: <name>", a link to the project new work goes to; absent while there is none (F59). Auto-growing textarea (max 8 lines), Enter sends, Shift+Enter newline. Left: attach menu (drawing, STEP, document). Chips: CAD system with connection dot, model chip showing **Local model** or **Cloud model** (privacy cue). Right: send button; becomes Stop while running. |
| Message | Streaming text with a soft caret. Copy action on hover or focus. |
| Tool-step row | One collapsed line: chevron and "3 steps done", "1 of 3 steps done" or "Applied 2 changes"; a change that failed says "The changes were not applied"; then the duration. A failed step stands under the closed line with its sentence. Expands to the steps in plain sentences with status icons; operation names and ids are behind "Show details" (F59). |
| Clarification card | The question in plain words, quick-answer chips for likely values, a free-text field. Required values are labeled "Needed to continue". |
| Drawing card (F34) | The sheet beside the values read from it; below 900 px the sheet is on top. Marks are numbered for waiting values, dashed for the others. The closed line names the other values: "Other values read (13), not used: 80.00 mm, …"; a value without a number says so (F59). Each waiting value has Confirm, Edit, Reject; there is no "confirm all". **Continue** is disabled until every one is decided. The sheet is white in both themes. |
| Plan card | "Values" with units and provenance chips (see §6), then "Steps" as plain sentences. A value that a sentence leaves out stands under it and is never folded (`step-values.ts`). The risk is in words: Reads only, Low risk, Changes an existing document, High risk. Operation names, ids and dependencies are behind one "Show details" (F59). Buttons: **Approve and run**, **Edit**, **Reject**. Approve is disabled while any critical parameter is assumed or unconfirmed. |
| Validation card | One line for each check, passed ones too, such as "expected 4, measured 3" with an icon and a word; failed checks come first. Summary line at top; it also counts warnings and what was not measured. The full table is in the Checks tab (F59). Footer states: "Geometric checks only. This does not certify the design." |
| Error card | What happened, why in one line, what to do next, a retry action if retryable. Code and request id are behind "Show details". An unknown code says "The app has no explanation for this error." (F59). No apology, no vague wording. |
| Impact report | The change with its id, the outcome, warnings, measured values, holes and everything not analyzed stay visible. Features without a problem become one line ("2 features affected, no problem found.", only when the change did not fail); features with a flag stay in a table "Features to look at" (F59). |
| Show details | `Details` in `components/ui`: closed at first, for ids, codes and repeated values only. **Never inside it:** values, assumed values, warnings, failed checks, "does not certify". Tests use `toBeVisible`, because `toContainText` also finds folded text (F59). |
| Jobs, dashboard | A job is named by the text of its request (80 characters, then "…"), never by its id. State, date and "Open conversation" stand beside it. A job without a chat says what it does ("Read an uploaded drawing"). The job page tells its steps in words; the raw log is behind "Show details" (F59). |
| Document page | Current revision first: check result, person, date, download, "Geometric checks only. This does not certify the design."; then "Geometry only", Export, all revisions, Compare (F59). |
| Activity | What happened in one sentence, by whom, and every value. A failure is in the sentence. An unknown event shows its code ("Other: …"). Both filters end with "Other / unknown"; a list that was read only in part says "This list is not complete" (F59). |
| Tables below 900 px | A table people act in (`table--stack`) becomes one block for each row, so no action is reached by scrolling sideways (F59). |
| Artifact panel tabs | On the screen the panel is called "Result". Preview · Feature tree · Checks · Files · History. Below 600 px each check is a block instead of a table row. Checks always ends with "Geometric checks only. This does not certify the design."; the text of the server stands below it (F59). |
| Viewer | Orbit, pan, zoom, fit, wireframe toggle, perspective/orthographic toggle, bounding-box dimensions overlay. Label: "This 3D picture is for viewing. The editable model is the CAD file." |
| Toast | Bottom center, 4 s, repeats the action verb ("Approved", "Exported STEP"). |
| Dialog | Centered card on a scrim; used for destructive actions and high-risk approval with explicit confirmation. |
| Skeletons | Shimmer-free pulse on `--surface-sunken`. |

## 6. CAD-specific patterns

- **Provenance chips** on every parameter: `You specified` (neutral), `Extracted from your message` (neutral, with source text on hover), `Confirmed by you from the drawing` (neutral, F34, only for a request with a drawing), `Derived` (neutral), `Assumed` (warning color, requires confirmation). Never show an assumed value in the same style as a user-given value. What a person said in words ("in the center") stands in the place of the number, with its chip, never as "not set" (F39).
- **Whole parts (F39):** after "Steps" come "Conventions" (no tick), "Expected after the build" (sizes, holes, volume, and what could not be worked out; never folded) and "Assumptions" with one tick for each sentence. "Approve and run" waits for every tick. The Edit window offers only lines that have an effect. The ticks are a rule of the web app; the server does not check them.
- **Dimension text** is always `value unit` in mono (`120.00 mm`), with tolerance when relevant (`±0.01 mm`).
- **Revision chips**: `r0003` in mono; the active revision is marked, old ones are read-only.
- **Approval gate**: a plan that modifies an existing document shows a before/after summary (changed features and expected geometry delta) above the buttons.
- **High-risk approval** requires typing the document name to confirm.

## 7. Motion

- 150 ms ease-out for hover, focus and toggles. 240 ms ease-out for the artifact panel slide.
- No entrance animations on messages beyond streaming text. No decorative motion.
- One orchestrated moment only: the greeting fades in on the empty state.
- Respect `prefers-reduced-motion`: remove slides and fades, keep state changes instant.

## 8. Copy

- Sentence case everywhere. Plain verbs. No exclamation marks.
- The same verb through the whole flow: button "Approve and run" → toast "Approved" → history "Approved by you".
- Errors: what happened + how to fix. Example: "FreeCAD did not respond within 60 s. Check that FreeCAD is installed, then retry."
- The product never says a design is "correct", "safe" or "compliant". It says "valid solid", "dimensions within tolerance".
- Looking at a page never creates anything. The first message, or the first attached drawing, creates the project "My designs" when there is none (F59).
- People are shown by name; two with the same name get their e-mail; an id without a name is "Unknown person (usr_…)" with the full id behind "Show details" (F59).
- Empty states invite an action: "No documents yet. Describe a part to create the first one."

## 9. Responsive

- ≥ 1200 px: three columns as drawn.
- 900–1199 px: sidebar collapsed to an icon rail with tooltips: open, new chat, dashboard, all projects, recent chats, settings, account (F59); artifact panel overlays at 55%.
- < 900 px: single column; sidebar becomes a drawer; the artifact panel is a full-screen sheet reached from an "Open preview" row in the conversation.
- Touch targets ≥ 40 px.

## 10. Accessibility

- Visible focus ring: 2 px `--accent` with 2 px offset on every interactive element.
- An opened drawer or sidebar over the page takes the focus and keeps it, Esc closes it, and the focus returns to where it was (F59).
- Full keyboard path: composer, plan approval, tabs (arrow keys), viewer controls, dialogs (focus trap, Esc closes).
- Never rely on color alone: pass/fail uses icon + text. Warnings use an icon + the word "Assumed".
- Live region announces streaming completion, plan ready, job finished, errors.
- 3D viewer is not the only way to read results: dimensions and checks are always available as text.

## 11. Don'ts

- No gradients, glassmorphism, neon, or drop shadows on cards.
- No avatars or mascots for the assistant. No Anthropic or Claude marks.
- No all-caps eyebrow labels or numbered decoration that does not encode a real sequence.
- No full-bleed colored headers. No more than one accent color.
- No hidden state: anything the agent assumed, skipped or could not validate is visible.

## 12. Review checklist (every UI feature)

- [ ] Light and dark screenshots captured (Playwright) and checked against §2 tokens
- [ ] Text contrast verified; focus ring visible
- [ ] Keyboard-only run through the feature's main flow
- [ ] 1280, 1024 and 390 px widths checked
- [ ] Error, empty, loading and streaming states exist
- [ ] Copy follows §8
- [ ] Provenance and validation language follows §6 and §8
