# Examples

Four runnable examples. Each has an `input.json` (every number it uses), an `expected.json` (what must come out, with
tolerances), and a `run.py` that exits 0 only when the independent FreeCAD measurement matches. None needs a language
model. Lengths are millimetres. `expected.json` values are worked out from the input by formula, then confirmed by
measurement, never copied from a run.

| Example | Needs | What it shows |
|---|---|---|
| [`mounting_plate`](mounting_plate/README.md) | a running server (Compose or `uvicorn`) | the flagship plate saved as a workflow and run twice through the HTTP API, with approval |
| [`bracket`](bracket/README.md) | FreeCAD on this machine | a stepped bracket: two pads, a corner fillet, through holes |
| [`two_part_assembly`](two_part_assembly/README.md) | FreeCAD | two blocks, a fixed joint and a slider joint, degrees of freedom, interference |
| [`drawing_roundtrip`](drawing_roundtrip/README.md) | FreeCAD | part to drawing PDF, read back, every dimension recovered |

Run from the repository root with the project's Python environment:

<!-- run: freecad -->
```bash
python examples/bracket/run.py
```

Each run uses a new folder under `output/examples/` (documents are never overwritten). The plate example needs a running server:

<!-- no-run: needs a running server -->
```bash
python examples/mounting_plate/run.py --base-url http://127.0.0.1:8000
```

Inside the container: `docker compose exec api python examples/bracket/run.py`.
The tests in `tests/e2e/test_examples.py` run all four (marker `freecad`).
