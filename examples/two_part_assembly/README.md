# two_part_assembly

Block A (20 x 20 x 10, grounded) and block B (10 x 10 x 10), joined once with a **fixed** joint and once with a
**slider** joint. Fixed: B ends centred on A's top face (5..15, 5..15, 10..20), 0 degrees of freedom, no interference.
Slider: 1 degree of freedom; the free axis is the face normal, so the joint does **not** hold B on A. The solver leaves
B where it was inserted, inside A, and the interference check says so. The example asserts what a slider guarantees
(x and y aligned, 1 degree of freedom) and that the interference answer agrees with the measured poses. To seat a part,
place it explicitly. Degrees of freedom are computed from joint types (`method: computed`), not reported by FreeCAD.
