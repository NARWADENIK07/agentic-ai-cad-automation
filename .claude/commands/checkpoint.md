---
description: Save mid-feature state so /clear or /compact is safe right now
---

Make the current session disposable. Nothing important may live only in this conversation.

1. Identify the IN_PROGRESS feature from `docs/plan/PROGRESS.md`.
2. Run the relevant tests and note the real result (counts, failing test ids).
3. Replace the "Work in progress" block in PROGRESS.md with facts only:
   - Feature id, branch, last commit hash.
   - Done so far (files, operations, tests added).
   - Next steps in order, specific enough to start without any chat history.
   - Failing or skipped tests and the suspected cause.
   - Decisions made but not yet written to DECISIONS.md, and questions still open for the user.
   - Commands needed to resume (for example the exact pytest line).
4. Write any decision into `docs/plan/DECISIONS.md` and any new module into `docs/plan/CODEMAP.md` now.
5. Commit everything as `wip(<id>): <short summary>`. Do not push. The commit hook rebuilds the build map (`docs/build-map`) when PROGRESS.md changed.
6. Reply with exactly:

   Checkpoint saved. Safe to run /clear (or /compact) now.
   Resume with: /start-feature
