# F39 step 5a: five reference parts on real FreeCAD

**Result: all five runs passed on 2027-01-02, on Linux. The drafts were hand-written, not made by a model.** This says nothing about what a model can do.

## What was run

- Commit `ceea0be3a0f0bfadcb544dfa5a11b4e6e15fc26a`, branch `feature/F39-step-5a`. The commit and the SHA-256 checksums were recorded at 13:08, before the first run (13:09 to 13:10, local time). Every run compared them before and after; nothing had changed.
- The owner started the runs with `scripts/f39_step5a.py`, one part at a time, one run per part.
- Each part went from its request and its hand-written draft through the chat code, an approval, real FreeCAD and the product's own checks to a saved file. A separate FreeCAD process measured a copy of the saved file. That measurement was compared with the sizes worked out by hand before the runs (`tests/fixtures/reference_parts/parts.json`, with the arithmetic).
- The approval was given by the test, not by a person. `whole_parts` was on only inside the test.
- The plan's expected sizes also agreed with the sizes by hand, before the approval.

## Results

Lengths in mm, volumes in mm^3. Limits: 0.01 mm for every length, hole diameter, hole place and hole depth; the volume limit is in the table.

| Part | Size by hand | Largest size difference | Volume by hand | Volume measured | Difference | Limit | Solids, by hand and measured | Holes, by hand and measured | Product checks passed |
|---|---|---|---|---|---|---|---|---|---|
| Spacer | 20 x 20 x 15 | 0 | 3534.291735 | 3534.291735 | 0.000000 | 0.01 | 1, 1 | 1, 1 | 15 of 15 |
| Bracket | 60 x 30 x 40 | below 0.000001 | 13739.491194 | 13739.491194 | 0.000000 | 0.01 | 1, 1 | 2, 2 | 20 of 20 |
| Shaft | 30 x 30 x 70 | below 0.000001 | 37120.218867 | 37120.202787 | -0.016080 | 0.03712 | 1, 1 | 0, 0 | 13 of 13 |
| Flange | 120 x 120 x 36 | below 0.000001 | 189737.242296 | 189737.242296 | 0.000000 | 0.01 | 1, 1 | 8, 8 | 36 of 36 |
| Enclosure | 100 x 70 x 40 | below 0.000001 | 51465.380160 | 51465.380160 | 0.000000 | 0.01 | 1, 1 | 4, 4 | 32 of 32 |

Holes, by hand and measured alike (diameter, direction, lower end of the axis, depth):

- Spacer: 10, Z, (0, 0, 0), 15.
- Bracket: 9, Z, (40, 15, 0), 5; and 7, X, (0, 14, 28), 5.
- Shaft: none.
- Flange: 30, Z, (0, 0, 0), 31; 36, Z, (0, 0, 31), 5; six of 6.8, Z, depth 16, at (45, 0, 0), (22.5, 38.971143, 0), (-22.5, 38.971143, 0), (-45, 0, 0), (-22.5, -38.971143, 0), (22.5, -38.971143, 0).
- Enclosure: four of 3.4, Z, depth 27.5, at (12, 12, 0), (88, 12, 0), (12, 58, 0), (88, 58, 0).

The shaft's volume uses 43 percent of its limit. FreeCAD gave about the same difference in F38 (0.016, D-096); the limit of one millionth was accepted there. No other difference is near its limit.

In every run the measurement was also compared with deliberately wrong sizes, each wrong by twice its limit, or with a wrong count or direction. All 50 were found (11 for each part with holes, 6 for the shaft).

## Limits of this result

- The drafts were hand-written, not made by a model.
- Linux only. Not verified on Windows.
- The comparison checks outer size, holes, volume and number of solids. It cannot see a keyway in the wrong place or a hub off center.
- The chat code ran directly, without the server or the web app.
- The first bolt hole on the X axis and the tap drill of 6.8 mm for M8 are conventions of the product, not values from the request.
- The results do not record the FreeCAD version. The environment facts in `PROGRESS.md` name 1.1.4 (Snap).

## What it means for the release of `whole_parts`

- Condition (c): **met with these limits by step 5a, on Linux.**
- Conditions (a) L-28 closed, (b) a model reached the target with 0 invented values, and (d) the plan card fixed: **still open.**
- `whole_parts` stays off for every model. No model is released.
- Step 5b, the final run with a model on all 60 requests, is blocked as before. Step 4 has not started.

## Where the results are

On the owner's computer, outside the repository: `~/cadstudio_evals/F39-step5a/ceea0be3a0f0/<part>/run_01/` (`result.json`, `log.txt`, the saved part). SHA-256 of the saved parts:

| Part | SHA-256 |
|---|---|
| Spacer | `f200da0246a20070baf74b16d9d6813bc9c1f55467d0e934894bb0f36c7e9ba2` |
| Bracket | `8ccad326e0f3cc6390336f304bf871842c787885c9df44e99a57bc72a5df2058` |
| Shaft | `d5e1761528c0b71ff3a1b0c8378182372cab366f3e741a7d2d838dfb56bb91ba` |
| Flange | `7cc89908e2f6aeaec189fe84507f97b111b50338c1595afe65d872cd99d08e52` |
| Enclosure | `a80061153de2eefe0149b3fe56aafa523cd8874fdb316733136631f21f935989` |
