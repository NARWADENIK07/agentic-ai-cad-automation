"""The registered operations on documents. Only what stands here can run."""

from .assembly import (
    _op_add_joint,
    _op_check_interference,
    _op_create_assembly,
    _op_insert_component,
    _op_inspect_assembly,
    _op_place_component,
)
from .drawing_annotations import _op_add_annotation, _op_set_title_block
from .drawing_details import _op_add_detail_view
from .drawing_dimensions import _op_add_dimension
from .drawing_export import _op_export_drawing
from .drawing_sections import _op_add_section_view
from .drawing_sheet import _op_create_drawing
from .drawing_views import _op_add_view
from .drilled import _op_add_boss
from .features import (
    _op_add_hole,
    _op_create_chamfer,
    _op_create_fillet,
    _op_modify_parameter,
)
from .inspection import _op_inspect_document, _op_inspect_shape
from .patterns import (
    _op_add_linear_pattern,
    _op_add_mirror,
    _op_add_polar_pattern,
)
from .planes import _op_create_datum_plane
from .shelled import _op_add_shell
from .sketch import _op_add_pad, _op_add_pocket, _op_create_sketch
from .turned import _op_add_groove, _op_add_revolve


MODEL_HANDLERS = {
    "create_sketch": _op_create_sketch,
    "add_pad": _op_add_pad,
    "add_pocket": _op_add_pocket,
    "inspect_document": _op_inspect_document,
    "add_hole": _op_add_hole,
    "create_fillet": _op_create_fillet,
    "create_chamfer": _op_create_chamfer,
    "modify_parameter": _op_modify_parameter,
    "create_datum_plane": _op_create_datum_plane,
    "add_revolve": _op_add_revolve,
    "add_groove": _op_add_groove,
    "add_linear_pattern": _op_add_linear_pattern,
    "add_polar_pattern": _op_add_polar_pattern,
    "add_mirror": _op_add_mirror,
    "add_boss": _op_add_boss,
    "add_shell": _op_add_shell,
    "create_assembly": _op_create_assembly,
    "insert_component": _op_insert_component,
    "place_component": _op_place_component,
    "add_joint": _op_add_joint,
    "inspect_assembly": _op_inspect_assembly,
    "check_interference": _op_check_interference,
    "create_drawing": _op_create_drawing,
    "add_view": _op_add_view,
    "add_section_view": _op_add_section_view,
    "add_detail_view": _op_add_detail_view,
    "add_annotation": _op_add_annotation,
    "set_title_block": _op_set_title_block,
    "add_dimension": _op_add_dimension,
    "export_drawing": _op_export_drawing,
    "inspect_shape": _op_inspect_shape,
}

_READ_ONLY_MODEL_OPERATIONS = (
    "inspect_document",
    "inspect_assembly",
    "check_interference",
    "export_drawing",
    "inspect_shape",
)

_NEW_DOCUMENT_OPERATIONS = ("create_sketch", "create_assembly", "create_drawing")

# What a batch may hold (D-088): operations that edit a Body or a drawing and write a new document.
_BATCH_OPERATIONS = (
    "create_sketch",
    "add_pad",
    "add_pocket",
    "add_hole",
    "create_fillet",
    "create_chamfer",
    "modify_parameter",
    "create_datum_plane",
    "add_revolve",
    "add_groove",
    "add_linear_pattern",
    "add_polar_pattern",
    "add_mirror",
    "add_boss",
    "add_shell",
    "create_drawing",
    "add_view",
    "add_section_view",
    "add_detail_view",
    "add_dimension",
    "add_annotation",
    "set_title_block",
)
