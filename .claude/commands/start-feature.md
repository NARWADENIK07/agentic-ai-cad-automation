---
description: Start or resume a feature from the plan (works right after /clear)
argument-hint: [feature id, e.g. F03 — optional]
---

You are starting or resuming a feature build in a fresh context. You have no memory of earlier sessions. The repository is the memory.

1. Read `docs/plan/PROGRESS.md`. Pick the target feature:
   - `$ARGUMENTS` if the user gave an id;
   - otherwise the first feature with status IN_PROGRESS;
   - otherwise the first NOT_STARTED feature whose dependencies are all DONE or SKIPPED.
2. If a dependency is not DONE or SKIPPED, stop. Say which one, and do not build anything.
3. Read only these files: the target feature file in `docs/plan/features/`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, and every file under that feature's "Read first". For UI features also read `docs/plan/DESIGN_SYSTEM.md`. Do not open other feature files.
4. If the status is IN_PROGRESS, read the "Work in progress" block in PROGRESS.md and continue from it. Run the test suite first to see the real state before trusting any note.
5. If the feature's Spec depth is `outline`: inspect the current code, rewrite the feature file into a detailed spec (keep the same headings, set Spec depth to `detailed`), summarise the changes to the user in at most 10 lines, and wait for a go-ahead before building.
6. Set the feature to IN_PROGRESS in PROGRESS.md. Create or switch to branch `feature/<id>-<slug>`.
7. Print a plan of at most 10 lines: what you will build, in what order, and which tests prove it.
8. Build in small steps. Run the relevant tests after each step. Commit at logical points.
9. If the context is getting heavy (many large files read, long test output), run `/checkpoint` instead of pushing on.
10. When every Definition-of-done item is satisfied, run `/finish-feature`.

Stay inside this feature's scope. Anything out of scope goes into PROGRESS.md → Open issues, not into the code.
