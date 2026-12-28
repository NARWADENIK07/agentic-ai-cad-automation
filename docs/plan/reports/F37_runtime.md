# F37: how much faster chains of steps are in one FreeCAD process

Measured on 2026-12-28 with `python scripts/bench_runtime.py`, code as at `be8d893`. **Linux only; Windows is not measured** (no machine).

## Result

**The product as built, with the document kept open, meets both marks.** The marks apply to it (D-088, reading approved by the owner on 2026-12-28).

| Work | Case | Runs | Median | Fastest to slowest | FreeCAD starts | Against single calls |
|---|---|---|---|---|---|---|
| Flagship drawing, mark 3× | single calls | 7 | 7.248 s | 7.174 to 7.284 s | 22 | |
| | **kept open (the product)** | 7 | 1.305 s | 1.304 to 1.365 s | 3 | **5.55×, met** |
| | reopened (comparison only) | 7 | 2.750 s | 2.709 to 2.811 s | 3 | 2.64× |
| Plate plan, three steps, mark 2.5× | single calls | 15 | 0.6869 s | 0.6664 to 0.7066 s | 3 | |
| | **kept open (the product)** | 15 | 0.2436 s | 0.2431 to 0.2649 s | 1 | **2.82×, met** |
| | reopened (comparison only) | 15 | 0.2633 s | 0.2432 to 0.2650 s | 1 | 2.61× |

- **The reopened case, in plain words:** if FreeCAD ran all steps in one process but opened the document again for each step, the flagship drawing would be 2.64 times faster than single calls. That is less than 3 times. The product does not work like that; the case exists only in a changed copy of the runtime made for this benchmark.
- **The plate has little room above its mark:** its fastest single run against its slowest kept-open run is 2.52×.

## How to read the plate

The times of the plate do not spread evenly. They fall into groups about 0.02 s apart, which is how often the app looks whether FreeCAD has ended (the likely cause; not examined further).

| Case | Runs near 0.243 s | Runs near 0.263 s |
|---|---|---|
| kept open | 11 | 4 |
| reopened | 5 | 10 |

So both cases have almost the same fastest and slowest run, but their medians lie in different groups. The difference between 2.82× and 2.61× is therefore mostly this step of 0.02 s; the averages, 0.249 s and 0.257 s, are 0.008 s apart.

## How it was measured

- Timed: `build_drawing` up to the checked SVG, and the three steps (sketch, pad, holes) through the adapter. Not timed: the connection to FreeCAD, the exports to PDF and DXF.
- Every run had an empty workspace; the order of the cases changed from round to round.
- Every run was checked: all 21 drawings have the same SVG checksum, all 45 plates the same volume and four holes.
- An untimed run counted the documents opened for a drawing: single calls 22, kept open 3, reopened 22.
- Computer: AMD Ryzen 5 9600X, 14 GB RAM, Linux 7.0.0-56-generic, Python 3.14.4, FreeCAD 1.1.4 (Snap). Before the run: 9.7 GB free, load 0.46. The desktop's file indexer was running.

## Every time, in seconds and in the order of the runs

- flagship drawing, single: 7.2264, 7.1883, 7.2835, 7.2658, 7.1744, 7.2478, 7.2719
- flagship drawing, kept open: 1.3059, 1.3052, 1.3040, 1.3047, 1.3652, 1.3224, 1.3038
- flagship drawing, reopened: 2.8092, 2.7307, 2.7093, 2.7893, 2.8110, 2.7293, 2.7499
- plate plan, single: 0.6866, 0.7064, 0.6869, 0.6678, 0.6872, 0.6864, 0.6871, 0.7066, 0.6879, 0.6866, 0.6875, 0.6866, 0.6865, 0.7066, 0.6664
- plate plan, kept open: 0.2432, 0.2639, 0.2433, 0.2434, 0.2439, 0.2469, 0.2433, 0.2431, 0.2649, 0.2635, 0.2436, 0.2644, 0.2434, 0.2433, 0.2440
- plate plan, reopened: 0.2432, 0.2438, 0.2635, 0.2461, 0.2636, 0.2650, 0.2633, 0.2633, 0.2635, 0.2634, 0.2635, 0.2633, 0.2636, 0.2432, 0.2434
