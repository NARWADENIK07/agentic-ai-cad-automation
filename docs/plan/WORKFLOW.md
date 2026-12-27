# WORKFLOW — building with Claude Code without losing anything

## Why `/clear` and `/compact` are safe here

`/clear` wipes the conversation. `/compact` replaces it with a summary. Neither touches files on disk, and `CLAUDE.md` is loaded into every session. So everything Claude Code needs to continue is stored in the repo:

| Lost on clear | Where it lives instead |
|---|---|
| What is done and what is next | `docs/plan/PROGRESS.md` |
| What each feature must do | `docs/plan/features/Fxx_*.md` |
| Interfaces and schemas | `docs/plan/CONTRACTS.md` |
| Where code lives | `docs/plan/CODEMAP.md` |
| Why choices were made | `docs/plan/DECISIONS.md` |
| Rules and commands | `CLAUDE.md` |
| The code itself | git |

## One-time setup

1. Copy `CLAUDE.md`, `.claude/` and `docs/plan/` into the root of the `agentic-ai-cad-automation` repository.
2. Commit: `docs: add build plan`.
3. Open a terminal in the repo and start `claude`.
4. Type `/start-feature F00`.

## The loop (every feature)

```
/start-feature        builds the next feature (or resumes the current one)
   … Claude builds, tests, commits …
/finish-feature       verifies done-criteria, updates state files, commits, tags
/clear                safe now; Claude said so
/start-feature        next feature, fresh context
```

## Which command, when

| Situation | Do this |
|---|---|
| Feature finished | `/finish-feature`, then `/clear` |
| Long feature, context getting heavy | `/checkpoint`, then `/clear` (or `/compact`), then `/start-feature` |
| Want to know where you are | `/status` |
| Switching to something unrelated | `/checkpoint` if mid-feature, then `/clear` |
| Claude seems to have forgotten a rule | Rules live in `CLAUDE.md`; run `/clear` and `/start-feature` |

Prefer `/clear` between features: a summary from `/compact` can carry stale or wrong details, while a clean start reads the files, which are the truth. Use `/compact` only mid-feature, right after `/checkpoint`.

## The build map

Open `docs/build-map/index.html` in a browser to see what is built, what is being built and what comes next. It reads `PROGRESS.md` and updates by itself:

- The commit hook rebuilds the map when `PROGRESS.md` is in the commit. Switch the hook on once per clone: `python scripts/check_growth.py --install`.
- Without the hook: `python scripts/gen_build_map.py`. A test fails while the map is stale, so CI finds it too.
- `docs/build-map/content.json` holds only the plain words. A new feature without words is shown with its name from the ledger.

## Rules for you

- Never `/clear` in the middle of a feature without `/checkpoint` first. Uncommitted work and unwritten decisions would exist only in the chat.
- If Claude finishes a feature and did not print "Safe to run /clear now", run `/finish-feature` yourself.
- Want a change to the plan? Edit the feature file or add an ADR in `DECISIONS.md`, commit it, then `/start-feature`.
- Add a new feature: copy any feature file, give it the next id, add a row to `PROGRESS.md`.
- Skip a feature: set its status to `SKIPPED` with a reason in Open issues. Dependents treat it as satisfied.

## If something goes wrong

| Symptom | Fix |
|---|---|
| `/start-feature` says a dependency is not DONE | Finish or skip that feature; do not force it |
| Tests fail at start of a resumed feature | Trust the test output over notes; fix, or `/checkpoint` with the failure recorded |
| PROGRESS.md and the code disagree | Run `/status`, then ask Claude to reconcile PROGRESS.md against `git log` and the tests |
| A session went off-plan | `git status`, discard or commit as `wip`, `/clear`, `/start-feature` |
| Context fills during a very large file read | `/checkpoint`, `/clear`, resume; features list the files to read, so reads stay small |

## What a feature session looks like

1. Claude reads PROGRESS.md, then only the feature file, CONTRACTS.md, CODEMAP.md and the files listed under "Read first".
2. For outline-depth features it first rewrites the spec against the real code and waits for your go-ahead.
3. It prints a plan of at most ten lines, builds in small steps, runs tests after each step, commits.
4. `/finish-feature` produces evidence for each Definition-of-done item before it marks anything done.
