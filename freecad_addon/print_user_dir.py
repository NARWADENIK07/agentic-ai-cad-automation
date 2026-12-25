# Run by scripts/install_freecad_addon.py inside FreeCAD: says where this FreeCAD keeps its add-ons.
import FreeCAD

print("CADSTUDIO_USER_DIR=" + FreeCAD.getUserAppDataDir())
