# drawing_roundtrip

Plate 120 x 80 x 10 with four 8 mm holes 10 mm from the edges. The example makes an ISO A3 drawing at 1:2 (first-angle, front and
top views, 15 dimensions chosen by the drawing engine), exports a PDF, then reads that PDF with the same intake code that
reads drawings people upload. The sheet unit is stated once by a person (`sheet_unit`), as the intake rules require.
Pass: all 15 dimensions are read back correctly and none is read wrongly without a flag. This is one synthetic drawing
made by our own engine, a regression check and not a claim about real drawings (see `docs/plan/reports/F25_accuracy.md`).
