# Rule packs (F26)

A rule pack is a YAML file of **configured checks** that a person or team writes for their own parts. The app runs the checks on the measured result of a build and reports each one with its rule id, the limit, the measured value and a citation you wrote. A pass means "this configured check passed". It never means the part is safe, compliant or manufacturable.

**The app ships no engineering numbers.** Every limit comes from the pack you upload. The only pack in the repository, `tests/fixtures/rule_packs/test_values.yaml`, is marked TEST VALUES ONLY and exists to exercise the evaluator.

## Format

```yaml
pack:
  id: my_plate_rules          # a-z 0-9 _, up to 60 characters
  version: 1                  # whole number; an upload must be greater than the stored latest version
  title: My plate rules
  owner_note: Where these limits come from (free text, optional)
rules:
  - id: hole_edge_distance    # unique inside the pack
    title: Hole edge distance
    check: min_hole_edge_distance
    params: {min: {factor_of_hole_diameter: <number>}}   # or {min: {value: <number>, unit: mm}}
    severity: warn            # warn (default) or fail
    applies_to: {intent: create_mounting_plate}          # optional; omit to apply to every request
    citation: {document: "Your document", locator: "section 4"}   # optional, shown in the report
```

Replace every `<number>` with a value from your own source. A limit is either a quantity with a unit (`mm`, `cm`, `m`, `in`; converted by code) or `factor_of_hole_diameter`. There is no expression language.

## The six checks

| `check` | `params` | Needs |
|---|---|---|
| `min_hole_edge_distance` | `min` | a rectangular plate (`create_mounting_plate`); otherwise the result is `unmeasured` |
| `min_hole_spacing` | `min` | two or more holes |
| `hole_diameter_range` | `min` and/or `max` | holes |
| `thickness_range` | `min` and/or `max` | a measured thickness |
| `bbox_max` | any of `x`, `y`, `z` | a measured bounding box |
| `hole_count_max` | `max` (whole number) | holes |

A check that cannot be measured is reported `unmeasured` (the run ends `warn`), never `pass`.

## Severity

`warn` makes the report status `warn`: the run completes and the revision is saved with `validation_status: warn`. `fail` ends the run with `VALIDATION_FAILED` and saves no revision.

## Limits and refusals on purpose

- At most 64 KiB, 1 to 100 rules, unique rule ids, no unknown keys, no unknown `check`.
- **YAML aliases (`&a` / `*a`) and duplicate keys are refused.** Aliases allow expansion bombs that fit under the size cap; a duplicate key silently overrides the earlier one, which would change a limit without anyone noticing (ADR D-037).
- The file is stored with its sha256. If the stored file no longer matches, the pack is **never evaluated** and the run fails closed (`INTERNAL_ERROR`, `details.reason = integrity`).
- A new version must be greater than the latest stored version (`CONFLICT`, `reason = version_not_newer`). Old versions are deactivated, not edited.

## API

`POST /api/v1/projects/{id}/rule-packs` (raw YAML body, engineer role or above), `GET /rule-packs?active_only=`, `POST /rule-packs/{rule_pack_id}/deactivate`.
