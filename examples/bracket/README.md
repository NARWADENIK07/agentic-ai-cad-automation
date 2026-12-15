# bracket

Base plate 80 x 40 x 6 with 5 mm rounded corners, a 60 x 12 x 24 riser padded from the plate's top, two 6 mm through
holes at (15, 28) and (65, 28). Operations: `create_sketch`, `add_pad` (twice), `create_fillet`, `add_hole`.
`python examples/bracket/run.py` builds it in a fresh folder, inspects the saved document independently and compares
bounding box (80 x 40 x 30), hole centres and volume (36011.947 mm3) with `expected.json`.
