import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import type { Approval, ImpactReportData, Plan } from "../../services/chat-api";
import { PlanCard } from "../chat/PlanCard";
import { ValidationCard } from "../chat/ValidationCard";
import { ImpactReportView } from "./ImpactReport";
import { changeLine, downstreamRows, featureRows, geometryRows, holeRows, outcomeLine, warningLines } from "./model";
import { STATUS_LABEL } from "./model";

const hole = (d: number, x: number) => ({ diameter_mm: d, center_mm: [x, 10, 0] });
const NOT = (kind: string, reason: string) => ({ kind, status: "not_analyzed" as const, reason, items: [] });

const report = (over: Partial<ImpactReportData> = {}): ImpactReportData => ({
  report_version: 1, document: "plate", base_revision_id: "rev_1",
  change: { feature_id: "holes_sketch", parameter: "diameter", old_mm: 8, new_mm: 10 },
  outcome: "ok", error: null,
  affected_features: [
    { id: "holes_sketch", type: "sketch", relation: "edited", state_before: "valid", state_after: "valid", changed: true, flags: [] },
    { id: "holes", type: "pocket", relation: "downstream", state_before: "valid", state_after: "valid", changed: false, flags: [] },
  ],
  geometry: {
    bounding_box_mm: { before: [120, 80, 10], after: [120, 80, 10], changed: false },
    volume_mm3: { before: 94992.4, after: 93861.4, delta: -1131.0 },
    holes: [{ before: hole(8, 10), after: hole(10, 10), flags: ["resized"] }, { before: hole(8, 110), after: hole(10, 110), flags: ["resized"] }],
  },
  validation: { status: "pass", checks: [] }, warnings: [],
  downstream: [
    { kind: "features", status: "analyzed", reason: "", items: ["holes_sketch", "holes"] },
    NOT("assemblies", "Assembly analysis is not available yet."), NOT("drawings", "Drawing analysis is not available yet."),
    NOT("exports", "Existing exports of this document were not looked up."), NOT("references_in_other_documents", "Cross-document references are not analyzed yet."),
  ],
  report_hash: "sha256:abc", ...over,
});

describe("impact report model", () => {
  it("states the change with old and new value in mm", () => {
    expect(changeLine(report())).toBe("holes_sketch.diameter: 8.00 mm → 10.00 mm");
    expect(changeLine(report({ change: { feature_id: "a", parameter: "b", old_mm: null, new_mm: 5 } }))).toBe("a.b: 5.00 mm");
  });
  it("gives before and after geometry with a signed volume difference", () => {
    const [box, volume] = geometryRows(report());
    expect(box).toMatchObject({ label: "Bounding box", before: "120.00 × 80.00 × 10.00 mm", changed: false });
    expect(volume).toMatchObject({ before: "94992.4 mm³", after: "93861.4 mm³ (−1131.0 mm³)", changed: true });
    expect(geometryRows(report({ geometry: null }))).toEqual([]);
  });
  it("labels each feature's role and result, and marks failures", () => {
    const rows = featureRows(report({ affected_features: [
      { id: "s", type: "sketch", relation: "edited", state_before: "valid", state_after: "valid", changed: true, flags: [] },
      { id: "p", type: "pocket", relation: "downstream", state_before: "valid", state_after: "error", changed: true, flags: ["failed", "state_changed"] },
      { id: "q", type: "pad", relation: "downstream", state_before: "valid", state_after: null, changed: false, flags: ["not_evaluated"] },
    ] }));
    expect(rows.map((r) => [r.role, r.result, r.bad])).toEqual([["Changed here", "Values changed", false], ["Depends on it", "Failed, State changed", true], ["Depends on it", "Not evaluated", false]]);
    expect(rows[1]).toMatchObject({ before: "Valid", after: "Error" });
  });
  it("describes holes that resized, moved or disappeared", () => {
    const rows = holeRows(report({ geometry: { ...report().geometry!, holes: [
      { before: hole(8, 10), after: hole(10, 10), flags: ["resized"] }, { before: hole(8, 110), after: null, flags: ["lost"] }, { before: null, after: hole(5, 60), flags: ["new"] },
    ] } }));
    expect(rows.map((r) => r.note)).toEqual(["Size changed", "No longer present", "New"]);
    expect(rows[1]).toMatchObject({ before: "Ø 8.00 mm at (110.0, 10.0)", after: "—" });
  });
  it("never shows an unanalyzed downstream kind as none", () => {
    const rows = downstreamRows(report());
    expect(rows.filter((r) => !r.analyzed).map((r) => r.kind)).toEqual(["Assemblies", "Drawings", "Existing exports", "References in other documents"]);
    expect(rows.find((r) => r.kind === "Assemblies")!.text).toBe("Assembly analysis is not available yet.");
    expect(rows[0]).toMatchObject({ kind: "Features", analyzed: true, text: "holes_sketch, holes" });
  });
  it("turns warning codes into plain sentences and passes unknown ones through", () => {
    expect(warningLines(report({ warnings: [{ code: "HOLE_LOST", message: "x" }, { code: "OTHER", message: "Custom text." }] }))).toEqual([
      "A hole of the current revision is no longer in the result.", "Custom text.",
    ]);
  });
  it("says why a failed change cannot be applied", () => {
    expect(outcomeLine(report({ outcome: "failed", error: { code: "GEOMETRY_VALIDATION_FAILED", message: "Geometry validation failed." } }))).toBe("The change cannot be applied: Geometry validation failed.");
  });
});

describe("impact report view", () => {
  it("renders the change, geometry, features, holes and the not-analyzed list as text", async () => {
    render(<ImpactReportView report={report()} />);
    expect(screen.getByTestId("impact-change")).toHaveTextContent("holes_sketch.diameter: 8.00 mm → 10.00 mm");
    const geometry = screen.getByRole("table", { name: "Geometry before and after" });
    expect(within(geometry).getByRole("row", { name: /Volume/ })).toHaveTextContent("93861.4 mm³ (−1131.0 mm³)");
    await userEvent.click(screen.getByText("Show details"));
    expect(within(screen.getByRole("table", { name: "Features without a problem" })).getAllByRole("row")).toHaveLength(3);
    expect(within(screen.getByRole("table", { name: "Holes before and after" })).getAllByRole("row")).toHaveLength(3);
    const downstream = screen.getByRole("list", { name: "Downstream" });
    expect(within(downstream).getAllByText("Not analyzed")).toHaveLength(4);
    expect(screen.getByText(/say nothing about strength, safety or compliance/)).toBeInTheDocument();
  });
  it("announces a failed report with an alert and shows failed features with words, not only color", () => {
    render(<ImpactReportView report={report({ outcome: "failed", error: { code: "GEOMETRY_VALIDATION_FAILED", message: "Geometry validation failed." },
      affected_features: [{ id: "holes", type: "pocket", relation: "downstream", state_before: "valid", state_after: "error", changed: true, flags: ["failed"] }] })} />);
    expect(screen.getByRole("alert")).toHaveTextContent("The change cannot be applied: Geometry validation failed.");
    expect(screen.getByRole("row", { name: /holes/ })).toHaveTextContent("Failed");
  });
  it("shows a feature of a type it does not know like any other (F38)", async () => {
    render(<ImpactReportView report={report({
      affected_features: [{ id: "case", type: "shell", relation: "downstream", state_before: "valid", state_after: "valid", changed: true, flags: [] }] })} />);
    await userEvent.click(screen.getByText("Show details"));
    const row = within(screen.getByRole("table", { name: "Features without a problem" })).getByRole("row", { name: /case/ });
    expect(row).toHaveTextContent("Depends on it");
    expect(row).toHaveTextContent("Valid → Valid");
    expect(row).toHaveTextContent("Values changed");
  });
  it("shows an unchanged request as a finished answer, not as a failure (D-074)", () => {
    const message = "Nothing to change: base_pad.length of plate is already 12 mm. No new revision was saved.";
    const unchanged = report({ outcome: "unchanged", warnings: [{ code: "NOTHING_TO_CHANGE", message }] });
    expect(STATUS_LABEL["unchanged"]).toBe("Nothing to change");
    expect(outcomeLine(unchanged)).toBe(message);
    render(<ImpactReportView report={unchanged} />);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText(/cannot be applied/)).not.toBeInTheDocument();
  });
  it("lists warnings", () => {
    render(<ImpactReportView report={report({ warnings: [{ code: "HOLE_LOST" }] })} />);
    expect(within(screen.getByRole("list", { name: "Warnings" })).getByText(/no longer in the result/)).toBeInTheDocument();
  });
});

describe("impact report, closed (F59 session 2)", () => {
  const table = () => screen.getByRole("table", { name: "Features to look at" });
  it("shows the change with its id, the outcome, every measured value and each hole", () => {
    render(<ImpactReportView report={report()} />);
    expect(screen.getByText("holes_sketch.diameter: 8.00 mm → 10.00 mm")).toBeVisible();
    for (const text of ["94992.4 mm³", "93861.4 mm³ (−1131.0 mm³)", "Ø 8.00 mm at (10.0, 10.0)", "Ø 10.00 mm at (110.0, 10.0)", "The change works on a copy of the current revision."]) expect(screen.getByText(text)).toBeVisible();
    expect(screen.getByText(/say nothing about strength, safety or compliance/)).toBeVisible();
  });
  it("shows warnings and everything that was not analyzed", () => {
    render(<ImpactReportView report={report({ warnings: [{ code: "HOLE_LOST" }] })} />);
    expect(screen.getByText("A hole of the current revision is no longer in the result.")).toBeVisible();
    for (const kind of ["Assemblies", "Drawings", "Existing exports", "References in other documents"]) expect(screen.getByText(kind)).toBeVisible();
    const marks = screen.getAllByText("Not analyzed");
    expect(marks).toHaveLength(4);
    for (const m of marks) expect(m).toBeVisible();
  });
  it("folds features without a problem into one line", async () => {
    render(<ImpactReportView report={report()} />);
    expect(screen.getByText("2 features affected, no problem found.")).toBeVisible();
    expect(screen.getByText("Changed here")).not.toBeVisible();
    await userEvent.click(screen.getByText("Show details"));
    expect(screen.getByText("Changed here")).toBeVisible();
  });
  it("does not say that there is no problem when the change failed or nothing was listed", () => {
    const { unmount } = render(<ImpactReportView report={report({ outcome: "failed", error: { code: "X", message: "It failed." } })} />);
    expect(screen.getByText("2 features affected.")).toBeVisible();
    unmount();
    render(<ImpactReportView report={report({ affected_features: [] })} />);
    expect(screen.getByText("0 features affected.")).toBeVisible();
  });
  it.each([["failed", "Failed"], ["missing_after", "Missing in the result"], ["state_changed", "State changed"], ["not_evaluated", "Not evaluated"], ["a_later_flag", "a_later_flag"]])("never folds a feature with the flag %s", (flag, text) => {
    const [ok] = report().affected_features;
    render(<ImpactReportView report={report({ affected_features: [ok!, { id: "holes", type: "pocket", relation: "downstream", state_before: "valid", state_after: "error", changed: true, flags: [flag] }] })} />);
    expect(screen.getByText("2 features affected, 1 to look at.")).toBeVisible();
    expect(within(table()).getByText("holes")).toBeVisible();
    expect(within(table()).getByText(text)).toBeVisible();
  });
});

describe("plan card for a change", () => {
  const plan = (): Plan => ({
    plan_id: "plan_1", document_name: "plate", risk: "modify", summary: "Change holes_sketch.diameter from 8 mm to 10 mm. Impact analysis on a copy: 2 features affected.",
    parameters: [{ id: "diameter", name: "diameter", value: 10, unit: "mm", source: "user", confirmed: true }],
    steps: [{ step: 0, feature_id: "holes_sketch", operation: "modify_parameter", operation_id: "op_1", description: "Change holes_sketch.diameter from 8 mm to 10 mm.", translation: "native", params: {} }],
    expectations: [], expected_outputs: ["A new revision of the document, saved only after you approve and validation passes."], assumptions: [],
    limitations: ["Not analyzed: assemblies, drawings, exports, references_in_other_documents."],
    change: { change_id: "chg_1", report_hash: "sha256:abc", report: report() },
  });
  const approval = (p: Plan): Approval => ({ plan: p, plan_hash: "h", policy: { risk: "modify", approval_required: true, explicit_confirmation: false, reasons: ["The plan edits an existing document; approval is always required."] } });
  const setup = () => {
    const fns = { onApprove: vi.fn(), onReject: vi.fn(), onEdit: vi.fn() };
    render(<ToastProvider><PlanCard item={{ id: "plan-1", kind: "plan", requestId: "req_1", approval: approval(plan()), decision: "pending" }} {...fns} /></ToastProvider>);
    return fns;
  };
  it("puts the impact report in the plan, in place of the operation list, and keeps the approval gate", async () => {
    const fns = setup();
    expect(screen.getByText("Changes an existing document")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Impact report" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Steps" })).not.toBeInTheDocument();
    expect(screen.getByText(/approval is always required/)).toBeInTheDocument();
    expect(screen.getByText(/Not analyzed: assemblies/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approve and run" }));
    expect(fns.onApprove).toHaveBeenCalledOnce();
  });
  it("edit offers the one value that can change and sends it as new_value", async () => {
    const fns = setup();
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    const input = screen.getByLabelText("New value of holes_sketch.diameter");
    expect(input).toHaveValue("10.00 mm");
    expect(screen.getByRole("button", { name: "Measure again" })).toBeDisabled();
    await userEvent.clear(input);
    await userEvent.type(input, "12 mm");
    await userEvent.click(screen.getByRole("button", { name: "Measure again" }));
    expect(fns.onEdit).toHaveBeenCalledWith({ new_value: "12 mm" });
  });

  const three = () => {
    const of = (feature_id: string, parameter: string, old_mm: number, new_mm: number) => ({ feature_id, parameter, old_mm, new_mm });
    const changes = [of("base_sketch", "box_length", 100, 120), of("base_sketch", "box_width", 60, 80), of("base_pad", "length", 30, 40)];
    const p = plan();
    p.change = { ...p.change!, report: report({ report_version: 2, change: changes[0]!, changes }) };
    const onEdit = vi.fn();
    render(<ToastProvider><PlanCard item={{ id: "plan-1", kind: "plan", requestId: "req_1", approval: approval(p), decision: "pending" }} onApprove={vi.fn()} onReject={vi.fn()} onEdit={onEdit} /></ToastProvider>);
    return onEdit;
  };
  it("shows every change of a request with several", () => {
    three();
    expect(screen.getAllByTestId("impact-change").map((e) => e.textContent)).toEqual([
      "base_sketch.box_length: 100.00 mm → 120.00 mm", "base_sketch.box_width: 60.00 mm → 80.00 mm", "base_pad.length: 30.00 mm → 40.00 mm",
    ]);
  });
  it("edits one of several values and sends only that one", async () => {
    const onEdit = three();
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getAllByLabelText(/^New value of/)).toHaveLength(3);
    const input = screen.getByLabelText("New value of base_sketch.box_width");
    await userEvent.clear(input);
    expect(screen.getByRole("button", { name: "Measure again" })).toBeDisabled();
    await userEvent.type(input, "70 mm");
    await userEvent.click(screen.getByRole("button", { name: "Measure again" }));
    expect(onEdit).toHaveBeenCalledWith({ new_value_2: "70 mm" });
  });
});

describe("result card of an applied change", () => {
  const LINE = "Holes and cuts stay where they were. They may no longer go through the part, or may end up inside it as a closed cavity: check the result. Sketch key_sketch sits on a fixed plane offset and does not follow this change.";
  const card = (warning_lines?: string[]) => render(<ValidationCard item={{ id: "v", kind: "validation", tolerances: {}, report: {
    outcome: "Change applied as a new revision and validated.", status: "completed", requested: "", plan: { plan_id: "p", summary: "", steps: [] }, executed: [], attempts: 1,
    validated: [{ source: "change", status: "pass", checks: [{ id: "shape_valid", expected: true, measured: true, status: "pass" }] }],
    change: { change_id: "chg_1", status: "applied", document: "shaft", change: { feature_id: "shaft_profile", parameter: "large_radius", old_mm: 15, new_mm: 18 }, affected_features: [], volume_delta_mm3: 1, warnings: ["SKETCH_PLANE_NOT_FOLLOWING"], warning_lines, not_analyzed: [] },
    revision: { revision_id: "rev_2", number: 2 }, limitations: [LINE, "Not analyzed: drawings."], error: null, disclaimer: "",
  } } as Parameters<typeof ValidationCard>[0]["item"]} />);

  it("shows the closed-cavity warning beside the saved revision, once, although every check passed (D-091)", () => {
    card([LINE]);
    expect(screen.getByTestId("change-applied")).toHaveTextContent("r0002");
    expect(within(screen.getByRole("list", { name: "Warnings about this change" })).getByRole("listitem")).toHaveTextContent(`Warning: ${LINE}`);
    expect(screen.getAllByText(/closed cavity/)).toHaveLength(1);
    expect(screen.getByText("Not analyzed: drawings.")).toBeInTheDocument();
  });
  it("keeps the line among the limits for a report made before the new field", () => {
    card();
    expect(screen.queryByRole("list", { name: "Warnings about this change" })).not.toBeInTheDocument();
    expect(screen.getByText(LINE)).toBeInTheDocument();
  });
  it("shows the same words in the impact report", () => {
    expect(warningLines(report({ warnings: [{ code: "SKETCH_PLANE_NOT_FOLLOWING", message: "Sketch key_sketch sits on a fixed plane offset and does not follow this change." }] }))).toEqual([LINE]);
  });
});
