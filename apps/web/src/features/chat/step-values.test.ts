import { expect, it } from "vitest";
import { valuesLeftOut } from "./step-values";

/* The sentences are the ones of the server (`describe` in agent_core/planning/plan.py), taken from its own code on 2026-12-30. */
const STEPS: [string, string, Record<string, unknown>, string[]][] = [
  ["create_sketch", "Sketch a circle of radius 8 mm.", {"sketch_id": "s", "plane": "XZ", "plane_offset": {"value": 7, "unit": "mm"}, "geometry": [{}], "constraints": [{}]}, ["Plane: XZ", "Plane offset: 7.00 mm"]],
  ["create_sketch", "Sketch on the XZ plane shifted by 7 mm: line, arc, with 1 constraints.", {"sketch_id": "s", "plane": "XZ", "plane_offset": {"value": 7, "unit": "mm"}, "geometry": [{}], "constraints": [{}]}, []],
  ["create_cylinder", "Create a cylinder of diameter 10 mm and height 40 mm.", {"radius": {"value": 5, "unit": "mm"}, "height": {"value": 40, "unit": "mm"}}, ["Radius: 5.00 mm"]],
  ["add_pocket", "Cut a pocket from sketch 's'.", {"feature_id": "p", "sketch_id": "s", "length": {"value": 4, "unit": "mm"}}, ["Length: 4.00 mm"]],
  ["add_pocket", "Cut a pocket from sketch 's'.", {"feature_id": "p", "sketch_id": "s", "through_all": true}, ["Through all: yes"]],
  ["add_revolve", "Revolve sketch 's' by 270° about the sketch's x axis, in the reverse direction.", {"feature_id": "r", "sketch_id": "s", "axis": "sketch_x", "angle": {"value": 270, "unit": "deg"}, "reversed": true}, []],
  ["add_shell", "Hollow the part out to a wall of 2 mm, open at the outermost +Z face; the wall goes inward, so the outer size stays.", {"feature_id": "b", "open_faces": [{}], "thickness": {"value": 2, "unit": "mm"}, "direction": "inward"}, []],
  ["add_hole", "Drill 1 holes of diameter 8 mm, through all, at (10, 20) mm from the plate's lower-left corner.", {"feature_id": "h", "placement": "corner", "diameter": {"value": 8, "unit": "mm"}, "through_all": true, "positions": [{}]}, ["Placement: corner"]],
  ["add_hole", "Drill 1 holes of diameter 8 mm, 8 mm deep, at (10, 20) mm from the plate's lower-left corner.", {"feature_id": "h", "diameter": {"value": 8, "unit": "mm"}, "depth": {"value": 8, "unit": "mm"}, "positions": [{}]}, []],
  ["add_hole", "Drill 1 hole of diameter 8 mm, 9 mm deep, with a counterbore of diameter 14 mm, 9 mm deep, at (10, 20) mm.", {"feature_id": "h", "diameter": {"value": 8, "unit": "mm"}, "depth": {"value": 9, "unit": "mm"}, "counterbore": {"diameter": {"value": 14, "unit": "mm"}, "depth": {"value": 9, "unit": "mm"}}, "positions": [{}]}, []],
  ["add_hole", "Drill 1 tapping-drill hole for M8, bore 6.8 mm, 20 mm deep, thread 12 mm deep, at (10, 20) mm. The thread is a note, not modeled. The drill values agree with FreeCAD's table, a Hartner drill poster naming DIN 336 and AMESweb, and have not been checked against the ISO or DIN text.", {"feature_id": "h", "diameter": {"value": 10, "unit": "mm"}, "thread": {"size": "M8", "depth": {"value": 12, "unit": "mm"}}, "depth": {"value": 20, "unit": "mm"}, "positions": [{}]}, ["Diameter: 10.00 mm"]],
  ["create_fillet", "Apply a fillet to all edges of the -X face at 20 mm.", {"feature_id": "f", "radius": {"value": 20, "unit": "mm"}, "selector": {"kind": "face", "on": {"normal": "-X", "at": {"offset": {"value": 20, "unit": "mm"}}}}}, ["Radius: 20.00 mm"]],
  ["create_chamfer", "Apply a chamfer to the outline of the outermost +Z face.", {"feature_id": "f", "size": {"value": 1, "unit": "mm"}, "selector": {"kind": "loop", "loop": "outer", "on": {"normal": "+Z", "at": "max"}}}, ["Size: 1.00 mm"]],
  ["create_fillet", "Apply a fillet to the round openings of diameter 8 mm in the outermost +Z face.", {"feature_id": "f", "radius": {"value": 1, "unit": "mm"}, "selector": {"kind": "loop", "loop": "inner", "diameter": {"value": 8, "unit": "mm"}, "expected_count": 4, "on": {"normal": "+Z", "at": "max"}}}, ["Radius: 1.00 mm", "Selector loop: inner", "Selector expected count: 4"]],
];

it.each(STEPS)("%s: %s", (operation, description, params, visible) => {
  const step = { step: 0, feature_id: "this", operation, operation_id: "op", description, translation: "native", params };
  expect(valuesLeftOut(step, [step])).toEqual(visible);
});
