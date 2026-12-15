import { describe, expect, it } from "vitest";
import type { WorkflowParam } from "../../services/automation-api";
import { MAX_ITEMS, bounds, canConfirmBatch, canRunWorkflow, checkItems, checkValues, countMatches, parseTable, progressLine, runAtIso } from "./model";

const P = (id: string, over: Partial<WorkflowParam> = {}): WorkflowParam => ({ id, label: id, kind: "length", unit: "mm", default: null, min: 1, max: 100, ...over });
const params = [P("length", { max: 1000 }), P("width", { default: 80 })];

describe("roles", () => {
  it("lets an engineer run but not confirm; reviewer, admin and owner confirm", () => {
    expect(canRunWorkflow("engineer")).toBe(true);
    expect(canRunWorkflow("reviewer")).toBe(false);
    expect(canRunWorkflow("viewer")).toBe(false);
    expect(canConfirmBatch("engineer")).toBe(false);
    expect(["reviewer", "admin", "owner"].every(canConfirmBatch)).toBe(true);
    expect(canConfirmBatch(null)).toBe(false);
  });
});

describe("checkValues", () => {
  it("uses a declared default for a blank field and never invents one", () => {
    const c = checkValues(params, { length: "120" });
    expect(c.values).toEqual({ length: 120, width: 80 });
    expect(c.errors).toEqual({});
    expect(checkValues(params, {}).errors.length).toBe("Needed to continue.");
  });
  it("accepts a decimal comma and reports bounds and non-numbers", () => {
    expect(checkValues(params, { length: "12,5" }).values.length).toBe(12.5);
    expect(checkValues(params, { length: "0.5" }).errors.length).toBe("At least 1 mm.");
    expect(checkValues(params, { length: "5000" }).errors.length).toBe("At most 1000 mm.");
    expect(checkValues(params, { length: "abc" }).errors.length).toBe("Enter a number.");
    expect(checkValues(params, { length: "Infinity" }).errors.length).toBe("Enter a number.");
  });
  it("shows bounds with the unit", () => {
    expect(bounds(P("a", { min: 2, max: 100 }))).toBe("2–100 mm");
    expect(bounds(P("a", { min: null, max: null, unit: null }))).toBe("");
  });
});

describe("parseTable", () => {
  it("reads tab and comma tables by parameter id", () => {
    expect(parseTable("length\twidth\n100\t50\n120\t60", params).rows).toEqual([{ length: "100", width: "50" }, { length: "120", width: "60" }]);
    expect(parseTable("length,width\n100,50", params).rows).toHaveLength(1);
  });
  it("refuses unknown or repeated columns, ragged rows, a missing header and too many rows", () => {
    expect(parseTable("length\tdepth\n1\t2", params).error).toContain("depth");
    expect(parseTable("length\tlength\n1\t2", params).error).toContain("twice");
    expect(parseTable("length\twidth\n1", params).error).toContain("Row 1");
    expect(parseTable("length", params).error).toContain("header");
    const many = ["length", ...Array.from({ length: MAX_ITEMS + 1 }, () => "10")].join("\n");
    expect(parseTable(many, params).error).toContain("at most");
  });
});

describe("checkItems", () => {
  it("is ok only when every row is valid and there are 1 to 200 rows", () => {
    expect(checkItems(params, [{ length: "100" }, { length: "110" }]).ok).toBe(true);
    const bad = checkItems(params, [{ length: "100" }, { length: "" }]);
    expect(bad.ok).toBe(false);
    expect(bad.errors[1]?.length).toBe("Needed to continue.");
    expect(checkItems(params, []).ok).toBe(false);
  });
});

describe("batch helpers", () => {
  it("summarises progress", () => {
    const counts = { queued: 1, running: 1, completed: 2, failed: 1, cancelled: 0, skipped: 0 };
    expect(progressLine({ counts, item_count: 5 })).toBe("3 of 5 finished · 1 failed");
    expect(progressLine({ item_count: 5 })).toBe("");
  });
  it("needs the exact item count typed", () => {
    expect(countMatches("5", 5)).toBe(true);
    expect(countMatches(" 5 ", 5)).toBe(true);
    expect(["4", "05x", "", "5.0"].some((t) => countMatches(t, 5))).toBe(false);
  });
  it("turns a local time into an ISO time or null", () => {
    expect(runAtIso("")).toBeNull();
    expect(runAtIso("nonsense")).toBeNull();
    expect(runAtIso("2030-01-02T03:04")).toMatch(/^2030-01-0\dT.*Z$/);
  });
});
