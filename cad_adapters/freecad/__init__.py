"""FreeCAD adapter package. Imports no FreeCAD module; the runtime runs in its own process."""

from cad_adapters.freecad.adapter import FreeCADAdapter, build_capabilities

__all__ = ["FreeCADAdapter", "build_capabilities"]
