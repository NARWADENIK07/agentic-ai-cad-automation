"""Box, cylinder, sphere and cone (F02), with their handler table."""

import math


# ---------------------------------------------------------------- handlers
# Each handler returns (object, expectation). expectation is a dict:
# {"bbox": (x, y, z), "volume": v}, all in mm / mm^3.


def _positive(params, key, upper=100000.0):
    value = float(params[key])
    if not (math.isfinite(value) and 0 < value <= upper):
        raise ValueError("%s must be in (0, %g]." % (key, upper))
    return value


def _handle_box(doc, params):
    length, width, height = (
        _positive(params, "length"),
        _positive(params, "width"),
        _positive(params, "height"),
    )
    obj = doc.addObject("Part::Box", "Box")
    obj.Length, obj.Width, obj.Height = length, width, height
    return obj, {"bbox": (length, width, height), "volume": length * width * height}


def _handle_cylinder(doc, params):
    radius, height = _positive(params, "radius"), _positive(params, "height")
    obj = doc.addObject("Part::Cylinder", "Cylinder")
    obj.Radius, obj.Height = radius, height
    return obj, {
        "bbox": (2 * radius, 2 * radius, height),
        "volume": math.pi * radius**2 * height,
    }


def _handle_sphere(doc, params):
    radius = _positive(params, "radius")
    obj = doc.addObject("Part::Sphere", "Sphere")
    obj.Radius = radius
    return obj, {
        "bbox": (2 * radius, 2 * radius, 2 * radius),
        "volume": 4.0 / 3.0 * math.pi * radius**3,
    }


def _handle_cone(doc, params):
    radius, height = _positive(params, "base_radius"), _positive(params, "height")
    obj = doc.addObject("Part::Cone", "Cone")
    obj.Radius1, obj.Radius2, obj.Height = radius, 0.0, height
    return obj, {
        "bbox": (2 * radius, 2 * radius, height),
        "volume": math.pi * radius**2 * height / 3.0,
    }


HANDLERS = {
    "create_box": _handle_box,
    "create_cylinder": _handle_cylinder,
    "create_sphere": _handle_sphere,
    "create_cone": _handle_cone,
}
