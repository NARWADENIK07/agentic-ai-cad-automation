"""The FreeCAD side of the app (F37): what runs inside FreeCAD's own Python.

Only FreeCAD's modules and the standard library, Python 3.11 syntax. ``freecad_runtime.py`` beside this folder is the
entry script. Top-level names are unique in the whole package: the macro export joins the modules into one file.
"""

# In this order every module needs only the ones before it.
MODULES = (
    "common",
    "documents",
    "validation",
    "primitives",
    "placement",
    "edges",
    "sketch",
    "shelled",
    "planes",
    "turned",
    "holes",
    "drilled",
    "patterns",
    "kept",
    "recognition",
    "features",
    "inspection",
    "assembly",
    "drawing_sheet",
    "drawing_views",
    "drawing_sections",
    "drawing_dimensions",
    "drawing_details",
    "drawing_annotations",
    "drawing_export",
    "conversion",
    "registry",
    "modeling",
    "batch",
    "main",
)
