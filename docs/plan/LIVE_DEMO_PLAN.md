# Live demo plan: words → plan → approval → FreeCAD draws it

Written 2026-12-25 against tag `F33-done`. Order and reasons: ADR D-068. State lives in `PROGRESS.md`; this page only gives the order and the gates.

## The goal

> "Create a box with length 100 mm, width 60 mm and height 30 mm."

The plan appears, a person approves it, and FreeCAD draws the sketch, the dimensions and the pad in an open window. The part is checked and saved as a revision. Then the same thing works from Claude through MCP.

## Decisions

1. **Continue in this repository.** Contracts, approval, execution, web app and revisions already exist here. A new repository would rebuild them.
2. **Keep LangGraph.** No OpenAI Agents SDK, no second state machine.
3. **MCP is a door for outside assistants**, not a layer between our agent and FreeCAD. It can propose and read, never approve.
4. **New documents only** in the live window. Editing a user's open file stays in F52.
5. **OpenAI-compatible provider first, Claude second.** One adapter covers OpenAI and most local model servers. Local stays the default.
6. **Linux first.** Windows stays unverified.

## The order

| # | Work | Command | Go on when |
|---|---|---|---|
| 1 | Bring `main` up to date | below | `main` equals `F33-done` and CI is green |
| 2 | Measure a real model | below | the pass rate is written in PROGRESS |
| 3 | **F57** Live view in FreeCAD (2 sessions) | `/start-feature F57` | plate and box are drawn on your own screen |
| 4 | **F36, session 1**: real provider and evaluation | `/start-feature F36` | a report with numbers for one local and one cloud model |
| 5 | **F58** MCP server (1 to 2 sessions) | `/start-feature F58` | Claude proposes a part, you approve it, it cannot approve itself |
| 6 | Record the demo, update the README | none | a 60 to 90 second video with a real model |

After that: CH-4, F34, and the roadmap as before. Give the feature id each time: without one, `/start-feature` takes F34.

### Step 1: `main`

`main` is 168 commits behind and nothing on it is missing from the F33 branch, so it can move forward without a merge commit.

```bash
git fetch origin --tags
git switch main
git merge --ff-only F33-done
git push origin main
```

Then apply this plan and commit it: `docs: plan the live FreeCAD view and the MCP server (F57, F58)`.

### Step 2: measure (no code)

The 22 golden requests (older notes say 23) have never been run on a real model. This is the largest unknown in the project.

```bash
ollama pull llama3.1:8b
OLLAMA_MODEL=llama3.1:8b python -m pytest tests/agent/test_golden_ollama.py -m ollama -s
```

Write the rate and the failed cases into PROGRESS (Open issues, F09 row). Then:

- **19 of 22 or more:** use the local model for the demo.
- **Fewer:** do step 4 before recording. Step 3 does not wait for it, because the drawing does not depend on the model.

The limit of 19 is a judgement, not a measured threshold. The test compares the status and the missing fields only; F36 adds the check for invented values.

## What is already proven

The prototype in [`spikes/F57`](spikes/F57/README.md) ran the real agent graph, approval gate, validation and revision store against an open FreeCAD 1.1.3 window. Nothing was sent before approval, and the plate and the box passed every check. The model answers were scripted, and the Snap FreeCAD on the development machine was not tried.

## Do not do now

- A new repository, or a CAD viewport inside the web page.
- Several agents (planner, sketcher, validator) where one graph works.
- An MCP tool per CAD step, or any approve tool.
- Editing the user's open document (F52), or an installer (F51).
