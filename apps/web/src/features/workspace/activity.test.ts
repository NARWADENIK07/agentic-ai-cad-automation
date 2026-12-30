import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { EVENT_LABEL, eventFacts, eventTitle, isKnownEvent } from "./activity";

const values = (facts: { value: string }[]) => facts.map((f) => f.value);

describe("the audit log in words", () => {
  it("has a different name for every event, so the filter has no two equal entries", () => {
    const names = Object.values(EVENT_LABEL);
    expect(new Set(names).size).toBe(names.length);
  });
  it("knows only events that the server really writes", () => {
    const files = (dir: string): string[] => readdirSync(dir).flatMap((f) => { const p = join(dir, f); return statSync(p).isDirectory() ? files(p) : p.endsWith(".py") ? [p] : []; });
    const root = join(process.cwd(), "../..");
    const source = [...files(join(root, "backend/app")), ...files(join(root, "agent_core"))].map((f) => readFileSync(f, "utf8")).join("\n");
    const missing = Object.keys(EVENT_LABEL).filter((k) => !source.includes(`"${k}"`) && !/^workflow_run_(approve|reject)$/.test(k));
    expect(missing).toEqual([]);
    expect(source).toContain('f"workflow_run_{decision}"');
  });
  it("does not take a word every object has for an event", () => {
    expect(isKnownEvent("toString")).toBe(false);
    expect(eventTitle("constructor", {})).toBe("Other: constructor");
  });
  it("says a failure in the sentence and its reason in words, with the code in the details", () => {
    expect(eventTitle("run_finished", { status: "failed" })).toBe("A run failed");
    const { shown, folded } = eventFacts("run_finished", { status: "failed", error: "EXECUTION_FAILED", operations: 3 });
    expect(values(shown)).toEqual(["A CAD step failed.", "3"]);
    expect(values(folded)).toEqual(["failed", "EXECUTION_FAILED"]);
  });
  it("keeps an error the app has no words for in sight", () => {
    expect(values(eventFacts("run_finished", { status: "failed", error: "A_LATER_ERROR" }).shown)).toEqual(["A_LATER_ERROR"]);
    expect(values(eventFacts("operation_attempt", { ok: false, error: { code: "A_LATER_ERROR", message: "The pad could not be built." } }).shown)).toEqual(["The pad could not be built."]);
  });
  it("shows what a plan assumes and its values, and has the whole plan in the details", () => {
    const plan = { document_name: "plate", summary: "A plate", steps: [{}, {}], parameters: [{ name: "length", value: 120, unit: "mm", source: "user", confirmed: true }, { name: "hole_offset", value: 10, unit: "mm", source: "default", confirmed: false }], assumptions: ["Holes 10 mm from the edges"], limitations: [], expected_outputs: ["FCStd"] };
    const { shown, folded } = eventFacts("plan_created", { plan_hash: "a".repeat(64), plan });
    expect(values(shown)).toEqual(["plate", "A plate", "2", "Length 120 mm, Hole offset 10 mm (assumed)", "Holes 10 mm from the edges"]);
    expect(values(folded)).toEqual(expect.arrayContaining(["a".repeat(64), "FCStd"]));
  });
  it("loses no value: everything is either shown or folded", () => {
    const data = { a: 1, b: null, c: [], d: {}, e: [1, 2], f: { g: { h: "deep" } }, i: [{ j: 1 }, { j: 2 }], change_id: "chg_1", on: false };
    const { shown, folded } = eventFacts("a_later.event", data);
    expect(values(shown)).toEqual(["1", "1, 2", "deep", "1", "2", "no"]);
    expect(values(folded)).toEqual(["empty", "none", "none", "chg_1"]);
  });
});
