import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import type { Check, Plan, PlanStep, Report } from "../../services/chat-api";
import { ErrorCard } from "./ErrorCard";
import { buildOperations } from "./model";
import { PlanCard } from "./PlanCard";
import { ToolSteps } from "./ToolSteps";
import { ValidationCard } from "./ValidationCard";

/* F59 session 2, rule 3: what must be readable without a click. `toBeVisible` on purpose: `toHaveTextContent` also finds folded text. */

const mm = (value: number) => ({ value, unit: "mm" });
const step = (n: number, feature_id: string, operation: string, description: string, params: Record<string, unknown>): PlanStep =>
  ({ step: n, feature_id, operation, operation_id: `op_${n}`, description, translation: "translated", params });
const SKETCH = step(0, "base_sketch", "create_sketch", "Sketch a 120 × 80 mm rectangle on the XY plane, lower-left corner at (0, 0) mm, fixed and fully dimensioned.", { sketch_id: "base_sketch", plane: "XY", plane_offset: mm(7), geometry: [{}], constraints: [{}, {}] });
const PAD = step(1, "base_pad", "add_pad", "Pad sketch 'base_sketch' by 10 mm.", { feature_id: "base_pad", sketch_id: "base_sketch", length: mm(10) });
const POCKET = step(2, "slot", "add_pocket", "Cut a pocket from sketch 'slot_sketch'.", { feature_id: "slot", sketch_id: "slot_sketch", length: mm(4) });
const FILLET = step(3, "round", "create_fillet", "Apply a fillet to all edges of the +Z face at 10 mm.", { feature_id: "round", radius: mm(10), selector: { kind: "face", on: { normal: "+Z", at: { offset: mm(10) } } } });
const HOLE = step(4, "holes", "add_hole", "Drill 1 hole of diameter 6 mm, 5 mm deep, with a counterbore of diameter 11 mm, 3 mm deep, at (10, 10) mm.", { feature_id: "holes", diameter: mm(6), depth: mm(5), counterbore: { diameter: mm(11), depth: mm(3.5) }, positions: [{}] });

const plan = (over: Partial<Plan> = {}): Plan => ({
  plan_id: "plan_1", document_name: "bracket", risk: "low", summary: "Create new part 'bracket' in 5 steps.",
  parameters: [
    { id: "plate_length", name: "Plate length", value: 120, unit: "mm", source: "user", confirmed: true },
    { id: "plate_width", name: "Plate width", value: 80, unit: "mm", source: "extracted", confirmed: true },
    { id: "offset", name: "Hole offset", value: 12.5, unit: "mm", source: "default", confirmed: false },
  ],
  steps: [SKETCH, PAD, POCKET, FILLET, HOLE], expectations: [], expected_outputs: ["A new revision."],
  assumptions: ["Hole offset (offset) is an assumed default."], limitations: ["base_sketch: position is pinned with a fixed point, not driven by a parameter"], ...over,
});
const showPlan = (p: Plan, reasons = ["The plan needs your approval."]) =>
  render(<ToastProvider><PlanCard item={{ id: "plan-1", kind: "plan", requestId: "req_1", proposedBy: "Helper", approval: { plan: p, plan_hash: "h", policy: { risk: p.risk, approval_required: true, explicit_confirmation: false, reasons } }, decision: "pending" }} onApprove={vi.fn()} onReject={vi.fn()} onEdit={vi.fn()} /></ToastProvider>);

describe("plan card, closed", () => {
  it("shows every value, its source, the assumed mark and the question to confirm it", () => {
    showPlan(plan());
    for (const text of ["120.00 mm", "80.00 mm", "12.50 mm", "You specified", "Extracted from your message", "Assumed"]) expect(screen.getByText(text)).toBeVisible();
    expect(screen.getByRole("checkbox", { name: "Confirm hole offset 12.50 mm" })).toBeVisible();
    expect(screen.getByText("Confirm the assumed value to approve.")).toBeVisible();
  });
  it("shows assumptions, limits, the reason for approval, who proposed it and the buttons", () => {
    showPlan(plan());
    for (const text of [/is an assumed default/, /position is pinned/, /The plan needs your approval/, /Proposed by assistant: Helper/, "bracket"]) expect(screen.getByText(text)).toBeVisible();
    for (const name of ["Approve and run", "Edit", "Reject"]) expect(screen.getByRole("button", { name })).toBeVisible();
  });
  it("shows what will change and says the risk in plain words", () => {
    showPlan(plan({ risk: "modify" }));
    expect(screen.getByText("A new revision.")).toBeVisible();
    expect(screen.getByText("Changes an existing document")).toBeVisible();
  });
  it.each([["low", "Low risk"], ["high", "High risk"], ["read", "Reads only"]] as const)("calls risk %s '%s'", (risk, text) => {
    showPlan(plan({ risk }));
    expect(screen.getByText(text)).toBeVisible();
  });
  it("shows each step as its sentence", () => {
    showPlan(plan());
    expect(screen.getByRole("heading", { name: "Steps" })).toBeVisible();
    for (const s of plan().steps) expect(screen.getByText(s.description)).toBeVisible();
  });
  it("shows the values that a sentence leaves out: plane offset, pocket depth, fillet radius", () => {
    showPlan(plan());
    expect(screen.getByText("Plane offset: 7.00 mm")).toBeVisible();
    expect(screen.getByText("Length: 4.00 mm")).toBeVisible();
    // 10 is in this sentence too, but it is the place of the face
    expect(screen.getByText("Radius: 10.00 mm")).toBeVisible();
  });
  it("shows a value when the sentence says another number for it", () => {
    showPlan(plan());
    expect(screen.getByText("Counterbore depth: 3.50 mm")).toBeVisible();
    expect(screen.queryByText("Counterbore diameter: 11.00 mm")).toBeNull();
  });
  it("shows a key and an operation it does not know", () => {
    showPlan(plan({ steps: [step(0, "x", "add_later", "Run add_later.", { feature_id: "x", twist: { value: 30, unit: "deg" }, style: "soft", teeth: 12, closed: true })] }));
    for (const text of ["Twist: 30.00 deg", "Style: soft", "Teeth: 12", "Closed: yes"]) expect(screen.getByText(text)).toBeVisible();
  });
  it("shows a value whose unit is not the unit of the sentence", () => {
    showPlan(plan({ steps: [{ ...PAD, params: { ...PAD.params, length: { value: 10, unit: "in" } } }] }));
    expect(screen.getByText("Length: 10.00 in")).toBeVisible();
  });
  it("keeps operation names, ids and raw lines behind Show details, and opens them", async () => {
    showPlan(plan());
    const codes = [/^add_pad · translated · depends on base_sketch$/, "feature_id: base_pad", "length: 10.00 mm"];
    for (const c of codes) expect(screen.getByText(c)).not.toBeVisible();
    await userEvent.click(screen.getByText("Show details"));
    for (const c of codes) expect(screen.getByText(c)).toBeVisible();
  });
});

const CHECKS: Check[] = [
  { id: "exp_bbox_x", expected: 120, measured: 120, status: "pass" }, { id: "exp_bbox_y", expected: 80, measured: 80.004, status: "pass" },
  { id: "exp_hole_count", expected: 4, measured: 3, status: "fail" }, { id: "exp_bbox_z", expected: 10, measured: 10.2, status: "warn" },
  { id: "hole_1_center", expected: [10, 10], measured: null, status: "unmeasured" },
];
const report = (over: Partial<Report> = {}): Report => ({
  outcome: "", status: "completed", requested: "", plan: { plan_id: "p", summary: "", steps: [] }, executed: [], attempts: 1, validated: [{ source: "plan", status: "fail", checks: CHECKS }],
  revision: { revision_id: "rev_1", number: 1 }, limitations: ["STEP was not exported."], error: null, disclaimer: "", ...over,
});
const showChecks = (r: Report) => render(<ValidationCard item={{ id: "v", kind: "validation", tolerances: { exp_bbox_y: { tolerance: 0.01, unit: "mm" } }, report: r }} />);

describe("validation card, without a click", () => {
  it("shows the failed check with both values and the word", () => {
    showChecks(report());
    const row = screen.getByText("Hole count").closest("li")!;
    expect(within(row).getByText("expected 4, measured 3")).toBeVisible();
    expect(within(row).getByText("Fail")).toBeVisible();
  });
  it("shows the check with a warning and the one that was not measured", () => {
    showChecks(report());
    expect(within(screen.getByText("Height (Z)").closest("li")!).getByText("Warning")).toBeVisible();
    expect(within(screen.getByText("Hole 1 center").closest("li")!).getByText("Not measured")).toBeVisible();
  });
  it("shows the values and the tolerance of a passed check too", () => {
    showChecks(report());
    const row = screen.getByText("Width (Y)").closest("li")!;
    expect(within(row).getByText("expected 80, measured 80.00, tolerance ±0.01 mm")).toBeVisible();
    expect(within(row).getByText("Pass")).toBeVisible();
  });
  it("puts the problems first and counts the warnings", () => {
    showChecks(report());
    const list = screen.getByRole("list", { name: "Check results" });
    expect(within(list).getAllByRole("listitem").map((li) => li.querySelector("strong")!.textContent)).toEqual(["Hole count", "Height (Z)", "Hole 1 center", "Length (X)", "Width (Y)"]);
    expect(screen.getByTestId("validation-summary")).toHaveTextContent(/^2 of 5 checks passed · 1 failed · 1 with a warning · 1 not measured$/);
  });
  it("shows the limits and that it does not certify the design", () => {
    showChecks(report());
    expect(screen.getByText("STEP was not exported.")).toBeVisible();
    expect(screen.getByText("Geometric checks only. This does not certify the design.")).toBeVisible();
  });
  it("shows the warning of an applied change", () => {
    showChecks(report({ change: { change_id: "c", status: "applied", document: "d", change: null, affected_features: [], volume_delta_mm3: 1, warnings: ["W"], warning_lines: ["Holes stay where they were."], not_analyzed: [] } as Report["change"] }));
    expect(screen.getByText("Holes stay where they were.")).toBeVisible();
  });
});

describe("steps row", () => {
  const ran = (n: number) => plan().steps.slice(0, n).map((s) => ({ step: s.step, operation: s.operation, operation_id: s.operation_id, attempt: 2 }));
  const row = (r: Report, p = plan()) => render(<ToolSteps item={{ id: "s", kind: "steps", nodes: [], operations: buildOperations(r, p), open: false, startedAt: "", endedAt: "", live: false }} />);
  it("names the failed step while it is closed", () => {
    row(report({ executed: ran(1), error: { code: "EXECUTION_FAILED", message: "x" } }));
    expect(screen.getByText("1 of 5 steps done")).toBeVisible();
    expect(screen.getByText("Step 2 failed: Pad sketch 'base_sketch' by 10 mm.")).toBeVisible();
  });
  it("says that all steps are done, and never that one failed", () => {
    row(report({ executed: ran(5) }));
    expect(screen.getByText("5 steps done")).toBeVisible();
    expect(screen.queryByText(/failed/)).toBeNull();
  });
  it("does not blame one step when a change as a whole was refused", () => {
    const p = plan({ steps: [step(0, "a", "modify_parameter", "Change a.", {}), step(1, "b", "modify_parameter", "Change b.", {})] });
    row(report({ error: { code: "GEOMETRY_VALIDATION_FAILED", message: "x" }, change: { status: "failed" } as Report["change"] }), p);
    expect(screen.getByText("The changes were not applied")).toBeVisible();
    expect(screen.queryByText(/Step 1 failed/)).toBeNull();
  });
  it("opens to sentences and left out values; names and ids need Show details", async () => {
    row(report({ executed: ran(5) }));
    await userEvent.click(screen.getByRole("button", { name: /5 steps done/ }));
    expect(screen.getByText("Radius: 10.00 mm")).toBeVisible();
    expect(screen.getByText("add_pad · 2 attempts")).not.toBeVisible();
    await userEvent.click(screen.getByText("Show details"));
    expect(screen.getByText("add_pad · 2 attempts")).toBeVisible();
  });
});

describe("error card", () => {
  const show = (code: string) => render(<ErrorCard item={{ id: "e", kind: "error", retryText: "again", error: { code, message: "FreeCAD did not respond.", retryable: true, correlation_id: "cor_1" } }} onRetry={vi.fn()} />);
  it("shows what happened, why, what next and Retry; the code needs Show details", async () => {
    show("EXECUTION_TIMEOUT");
    for (const text of ["FreeCAD did not respond.", /took longer than its time limit/, /simplify the part/]) expect(screen.getByText(text)).toBeVisible();
    expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
    expect(screen.getByText("EXECUTION_TIMEOUT · cor_1")).not.toBeVisible();
    await userEvent.click(screen.getByText("Show details"));
    expect(screen.getByText("EXECUTION_TIMEOUT · cor_1")).toBeVisible();
  });
  it("says so when there is no explanation, without a code", () => {
    show("SOMETHING_NEW");
    expect(screen.getByText("The app has no explanation for this error.")).toBeVisible();
    expect(screen.getByText("SOMETHING_NEW · cor_1")).not.toBeVisible();
  });
});
