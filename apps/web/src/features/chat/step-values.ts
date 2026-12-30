/** Which values of a step stay beside its sentence (F59, rule 3). Everything stays visible unless it is known to be an id or to be said already. */
import type { PlanStep } from "../../services/chat-api";
import { formatQuantity, humanize } from "./model";

/** `{mm}`, `{deg}` and `{}` stand for the value; the rest is the exact wording of the server's sentence, as a regular expression. */
const FACE = (at: string) => ({ [`${at}.normal`]: "the (?:(?:outermost|innermost) )?{} face", [`${at}.at.offset`]: "face at {mm}" });
const EDGES = { ...FACE("selector.on"), "selector.diameter": "openings? of diameter {mm} in" };
const NUM = "[\\d.]+";

/** Per operation: where the sentence says a value. A path that is not here, or a phrase that is not found, leaves the value visible. */
const SAID: Record<string, Record<string, string>> = {
  create_box: { length: "box {mm=} ×", width: "× {mm=} ×", height: `box ${NUM} × ${NUM} × {mm}` },
  create_cylinder: { height: "and height {mm}" },
  create_sketch: { plane: "on the {} plane", plane_offset: "plane shifted by {mm}", ...FACE("on") },
  create_datum_plane: { plane: "from the {} plane", offset: "datum plane {mm} from", "tilt.angle": "turned by {deg} about", "tilt.axis": "about its {} axis", ...FACE("on") },
  add_pad: { length: "' by {mm}", ...FACE("up_to") },
  add_pocket: FACE("up_to"),
  add_revolve: { angle: "' by {deg} about" },
  add_groove: { angle: "' by {deg} about" },
  add_polar_pattern: { count: " {} times over", angle: "times over {deg} about", axis: "about the {} axis" },
  add_mirror: { plane: "at the {} plane" },
  add_boss: { diameter: "of diameter {mm} and height", height: "and height {mm} on", ...FACE("on") },
  add_shell: { thickness: "to a wall of {mm}", direction: "the wall goes {}" },
  add_hole: {
    diameter: "^Drill \\d+ holes? of diameter {mm}", depth: `^Drill \\d+ (?:holes? of diameter ${NUM} mm|tapping-drill holes? for [^,]+, bore ${NUM} mm), {mm} deep`,
    "counterbore.diameter": "counterbore of diameter {mm}", "counterbore.depth": `counterbore of diameter ${NUM} mm, {mm} deep`,
    "countersink.diameter": "countersink of diameter {mm}", "countersink.angle": `countersink of diameter ${NUM} mm and {deg}`,
    "thread.size": "tapping-drill holes? for {},", "thread.depth": ", thread {mm} deep",
  },
  create_fillet: EDGES,
  create_chamfer: EDGES,
};

/** Words that the sentence uses for choices that are not numbers. */
const CHOICE: Record<string, string> = {
  max: "outermost", min: "innermost", outer: "the outline of", face: "all edges of", loop: "the (?:outline of|round opening)",
  sketch_x: "the sketch's x axis", sketch_y: "the sketch's y axis", construction_line: "its construction line",
};
const YES: Record<string, string> = { through_all: "through all", reversed: "in the reverse direction" };

type Leaf = { path: string; value: unknown };
const isQuantity = (v: object): v is { value: number; unit: string } => typeof (v as { value?: unknown }).value === "number" && typeof (v as { unit?: unknown }).unit === "string";

/** The single values of an operation. Lists carry no single value here; they are counted in the details. */
function leaves(params: Record<string, unknown>, prefix = ""): Leaf[] {
  return Object.entries(params).flatMap(([key, value]) => {
    const path = prefix + key;
    if (value === null || value === undefined || Array.isArray(value)) return [];
    if (typeof value === "object" && !isQuantity(value)) return leaves(value as Record<string, unknown>, `${path}.`);
    return [{ path, value }];
  });
}

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const END = { mm: " mm(?![\\w])", deg: "°" } as const;

function isSaid({ path, value }: Leaf, step: PlanStep): boolean {
  const says = (pattern: string) => new RegExp(pattern).test(step.description);
  if (value === true) return Object.hasOwn(YES, path) && says(YES[path]!);
  if (typeof value === "string" && Object.hasOwn(CHOICE, value) && says(CHOICE[value]!)) return true;
  const phrases = Object.hasOwn(SAID, step.operation) ? SAID[step.operation]! : {};
  const phrase = Object.hasOwn(phrases, path) ? phrases[path]! : null;
  if (phrase === null || value === false) return false;
  if (typeof value === "object") {
    const { value: n, unit } = value as { value: number; unit: string };
    if (unit === "mm") return /\{mm=?\}/.test(phrase) && says(phrase.replace("{mm=}", escape(String(n))).replace("{mm}", escape(String(n)) + END.mm));
    return unit === "deg" && phrase.includes("{deg}") && says(phrase.replace("{deg}", escape(String(n)) + END.deg));
  }
  return phrase.includes("{}") && says(phrase.replace("{}", escape(String(value))));
}

const text = (value: unknown): string =>
  typeof value === "object" ? formatQuantity((value as { value: number }).value, (value as { unit: string }).unit) : typeof value === "boolean" ? (value ? "yes" : "no") : String(value);

/** `Radius: 2.00 mm` for each value that the sentence of the step leaves out. Ids of features are not values. */
export function valuesLeftOut(step: PlanStep, steps: PlanStep[]): string[] {
  const ids = new Set(steps.map((s) => s.feature_id));
  return leaves(step.params)
    .filter(({ path, value }) => !/(^|[._])(feature|sketch)_id$/.test(path) && !(typeof value === "string" && ids.has(value)))
    .filter((leaf) => !isSaid(leaf, step))
    .map(({ path, value }) => `${humanize(path.replace(/\./g, " "))}: ${text(value)}`);
}
