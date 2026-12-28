"""Entry script of the FreeCAD runtime (CONTRACTS C13, C14). Runs INSIDE FreeCAD's own Python.

Launched as ``freecadcmd freecad_runtime.py`` with two environment variables, both set by the app:
``CADSTUDIO_REQUEST_FILE``, the path of the request, and ``CADSTUDIO_RUNTIME_PATH``, the folder that holds the package
``cad_runtime``. The package reads the request, runs one registered handler, validates the resulting geometry and writes
``response.json`` next to the request. It never imports anything from this repository (FreeCAD's Python is a different
interpreter) and it only runs handlers listed in its tables; request text is never executed.

This file also gives out every name of the package, so code that loads it as one module keeps working (F37).

Units: millimetres, mm^2, mm^3.

How to add an operation handler
-------------------------------
1. Write ``def _op_xxx(App, doc, params, ctx) -> data`` in the module of its domain in ``cad_runtime``.
2. Register it in ``MODEL_HANDLERS`` in ``cad_runtime/registry.py``.
3. Add the matching app-side schema in ``cad_engine/schemas``.
"""

import importlib
import os
import sys


def _load_package():
    """The modules of ``cad_runtime``. The folder is on ``sys.path`` only while they are imported."""
    folder = os.environ.get("CADSTUDIO_RUNTIME_PATH") or os.path.dirname(
        os.path.abspath(__file__)
    )
    sys.path.insert(0, folder)
    try:
        package = importlib.import_module("cad_runtime")
        return [
            importlib.import_module("cad_runtime." + name) for name in package.MODULES
        ]
    finally:
        sys.path.remove(folder)


for _module in _load_package():
    globals().update({k: v for k, v in vars(_module).items() if k[:2] != "__"})

# The request path arrives in an environment variable, not argv: FreeCAD tries
# to open every command-line argument as a document. A plain import (unit
# tests) has no variable set and therefore runs nothing.
if os.environ.get("CADSTUDIO_REQUEST_FILE"):
    _module.main(os.path.abspath(os.environ["CADSTUDIO_REQUEST_FILE"]))
