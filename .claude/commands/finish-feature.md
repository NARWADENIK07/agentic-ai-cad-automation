---
description: Verify the feature is done, update all state files, commit, and announce that /clear is safe
---

Close out the IN_PROGRESS feature so the next session can start with zero conversation context.

1. Open the feature file from PROGRESS.md. Go through its Definition of done item by item and attach evidence for each (command output, file path). If any item fails, stop and fix it or report it. Do not continue.
2. Run lint, type checks (if configured), the full unit test suite, and the feature's integration tests. Show the counts. Never claim a pass you did not see.
3. Update the state files:
   - `docs/plan/CODEMAP.md`: every new or changed module, with path, purpose and public entry points.
   - `docs/plan/CONTRACTS.md`: only if a contract changed. That requires an ADR in `DECISIONS.md` and a line in PROGRESS.md → Contract changes log.
   - `docs/plan/DECISIONS.md`: every decision taken during the feature.
   - The feature file's "Handoff" section: facts the later features need (paths, names, numbers, gotchas). Facts only.
   - `CLAUDE.md`: only if default commands or conventions changed.
4. Update `docs/plan/PROGRESS.md`: status DONE, date, test counts, commit hash; clear the "Work in progress" block; set "Next up"; add open issues or tech debt.
   The build map follows by itself: the commit hook rebuilds `docs/build-map/data.js` from PROGRESS.md (by hand: `python scripts/gen_build_map.py`). Check the words in `docs/build-map/content.json`: new test counts, a `done` date for a track step without an id, plain words for a new feature or problem.
5. Commit as `feat(<id>): <title>` and tag `<id>-done`. Do not push unless the user asks.
6. If this feature completes a milestone (see 00_MASTER_PLAN.md), say so and list the milestone's acceptance checks with their results.
7. Finish with exactly this message, filled in:

   ✅ <id> done. State is saved in docs/plan/PROGRESS.md.
   Safe to run /clear now.
   Next: <next id> — <title>. After /clear, type: /start-feature
