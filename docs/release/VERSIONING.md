# Version policy

- **Product version** lives in the `VERSION` file at the repository root (one line, SemVer, e.g. `0.1.0-beta.1`). The API
  (`GET /api/v1/diagnostics` field `version`, OpenAPI `info.version`) and the desktop About box read it through
  `common/version.py`. Nothing else holds a copy; the git tag must equal `v` + the file content.
- **SemVer.** `0.y.z` while the product is pre-1.0: a change in `y` may break users, `z` is fixes only. `-beta.N` marks a
  pre-release; it stays until a human has reviewed the exit criteria in `RELEASE_CHECKLIST.md`.
- **Contracts** (`docs/plan/CONTRACTS.md`) have their own version (now 1.14). Every release note states it. A change to a
  frozen shape needs an ADR first (CLAUDE.md rule 10).
- **Migrations** are forward-only (Alembic). Each release lists the migration heads it adds; there is no downgrade
  support. Back up the database volume before upgrading.
- **Changelog.** `CHANGELOG.md` is updated in the same commit as the change; the release commit moves "unreleased" to a date.
- **Tags.** Annotated tag `vX.Y.Z[-pre]` on the release commit. The per-feature `Fxx-done` tags are internal markers.
