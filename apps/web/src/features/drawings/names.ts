/** Plain names for what the server calls by an id (F59). A name says what is meant, never more than the server's check does. `null`: not known, and the caller shows the id itself. */

/** What a warning is about. What it says stands only in the server's message. */
const WARNING_TOPIC = new Map([
  ["DRAWING_OMITS_HOLES", "Holes without dimensions"], ["DRAWING_SOURCE_CHANGED", "Part and drawing"], ["DIMENSIONS_REGROUPED", "Equal holes"],
  ["DXF_OMITS_DIMENSIONS", "Hole positions"], ["DXF_OMITS_CENTER_MARKS", "Center marks"], ["DXF_OMITS_VIEW_GRAPHICS", "View labels and markings"], ["DXF_HIDDEN_EDGES_SOLID", "Hidden edges"],
  ["DXF_OMITS_TITLE_BLOCK", "Title block"], ["DXF_OMITS_PROJECTION", "Projection"], ["FCSTD_SAMPLE_TITLE_BLOCK", "Title block in FreeCAD"], ["FCSTD_PAGE_NOT_READABLE", "Page in FreeCAD"],
]);
export const warningTopic = (code: string): string | null => WARNING_TOPIC.get(code) ?? null;

const DIRECTION = new Set(["front", "top", "left", "right", "isometric"]);
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function viewLabel(id: string): string | null {
  if (DIRECTION.has(id)) return `${upper(id)} view`;
  const cut = /^(sec|det)_([a-z])$/.exec(id);
  return cut ? `${cut[1] === "sec" ? "Section" : "Detail"} ${cut[2]!.toUpperCase()}` : null;
}

/** `hole_2` or `hole_group_0`. The number is the one of the id, so both can be compared. */
export function featureName(id: string): string | null {
  const m = /^hole_(group_)?(\d+)$/.exec(id);
  return m ? `Hole ${m[1] ? "group " : ""}${m[2]}` : null;
}

const SIDE: Record<string, string> = { d: "diameter", x: "position X", y: "position Y", depth: "depth" };
export function dimensionName(id: string): string | null {
  const overall = /^overall_([xyz])$/.exec(id);
  if (overall) return `Overall size ${overall[1]!.toUpperCase()}`;
  const hole = /^(hole_(?:group_)?\d+)_(d|x|y|depth)$/.exec(id);
  return hole ? `${featureName(hole[1]!)}: ${SIDE[hole[2]!]}` : null;
}

const CHECK = new Map([
  ["drawing_present", "The drawing has views"], ["view_count", "Number of views"], ["views_no_overlap", "Views do not overlap"], ["views_inside_sheet", "Views are inside the sheet"],
  ["source_linked", "Made from the stored part"], ["source_solid_count", "Number of solids in the part"], ["titleblock_fields", "Title block fields"],
  ["projection_arrangement", "Views are placed as the projection says"], ["projection_symbol_present", "Projection is stated on the sheet"], ["dimension_labels_clear", "Labels do not touch"],
  ["export_nonempty", "File is not empty"], ["export_reread", "File can be read back"], ["dxf_reread", "DXF can be read back"], ["dxf_text_places", "Places of the texts in the DXF"],
  ["pdf_vector_only", "PDF has no pictures, only lines and text"],
]);
type Rule = [pattern: RegExp, name: (id: string) => string | null, what: string];
const RULES: Rule[] = [
  [/^dimension_present_(.+)$/, dimensionName, "is on the drawing"],
  [/^dimension_value_(.+)$/, dimensionName, "value"],
  [/^dimension_geometry_(.+)$/, dimensionName, "matches what is drawn"],
  [/^dimension_holes_(.+)$/, dimensionName, "stands for the right holes"],
  [/^callout_count_(.+)$/, dimensionName, "number of holes"],
  [/^hole_(\d+)_hidden$/, (n) => `Hole ${n}`, "is hidden, as listed"],
  [/^sheet_fit_(.+)$/, viewLabel, "fits inside the frame"],
  [/^view_(.+)_scale$/, viewLabel, "scale"],
  [/^view_(.+)_visible_edges$/, viewLabel, "shows edges"],
  [/^view_(.+)_center_marks$/, viewLabel, "center marks"],
  [/^section_(.+)_hatch_area$/, viewLabel, "hatched area"],
  [/^detail_(.+)_scale_measured$/, viewLabel, "measured scale"],
];
export function checkName(id: string): string | null {
  const fixed = CHECK.get(id);
  if (fixed) return fixed;
  for (const [pattern, name, what] of RULES) {
    const of = pattern.exec(id)?.[1];
    const known = of === undefined ? null : name(of);
    if (known) return `${known}: ${what}`;
  }
  return null;
}
