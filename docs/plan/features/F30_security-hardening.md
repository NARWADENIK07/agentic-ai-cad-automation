# F30 — Security review and hardening

| | |
|---|---|
| Phase | 7 Release |
| Depends on | F27, F20 |
| Spec depth | outline |
| Branch | `feature/F30-security-hardening` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F30`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Walk the release gate: no unrestricted code paths, project authorization everywhere, protected bridge, safe file handling, redacted logs, scanned dependencies.

## 2. Read first

- Root `CLAUDE.md` (rules)
- `docs/plan/DECISIONS.md` (security ADRs)
- `docs/plan/CODEMAP.md`

## 3. Build

- Threat model document covering uploads, agent inputs, retrieved text, bridge, workers, storage and logs.
- Security test suite: cross-project access across all routes, path traversal fuzzing, malformed operations, prompt-injection fixtures in PDF, drawing and CAD metadata, unauthorized bridge messages, upload abuse, secret redaction.
- Dependency audit for Python and npm; pin and lock.
- Review of every place that launches a process or reads a path; add limits where missing.
- Fix findings; list residual risks in a known-limitations register.

## 4. Out of scope (do not build)

- External penetration test (recommended before commercial launch)

## 5. Contracts touched

None expected.

## 6. Tests required

- The security suite runs in CI
- Audit tools report no unresolved critical findings

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Release gate checklist complete with evidence
- [ ] Known-limitations register published
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Residual risks
- How to run the security suite

_Not yet written._
