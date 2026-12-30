import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { Plan, Report } from "../../services/chat-api";
import { buildOperations } from "./model";
import { ToolSteps } from "./ToolSteps";

/** CH-8-RAN-LABEL: the change service applies a change as a whole, so `report.executed` is empty although it worked. */
const NAMES = ["box_length", "box_width", "box_height"];
const planOf = (count: number, operation = "modify_parameter") =>
  ({ steps: NAMES.slice(0, count).map((name, step) => ({ step, feature_id: "base_sketch", operation, operation_id: `op_${step}`, description: `Change ${name}.`, translation: "native", params: {} })) }) as unknown as Plan;
const reportOf = (change: string | null, over: object = {}) =>
  ({ outcome: "", executed: [], error: null, validated: [], plan: { steps: [] }, change: change && { change_id: "chg_1", status: change }, ...over }) as unknown as Report;
const show = (report: Report, plan: Plan) =>
  render(<ToolSteps item={{ id: "s1", kind: "steps", nodes: [], operations: buildOperations(report, plan), open: false, startedAt: "", endedAt: "", live: false }} />);

test.each([[1, "Applied 1 change"], [3, "Applied 3 changes"]])("an applied change of %i sizes says so", async (count, text) => {
  show(reportOf("applied"), planOf(count));
  const head = screen.getByRole("button");
  expect(head).toHaveTextContent(text);
  expect(head).not.toHaveTextContent("steps");
  await userEvent.click(head);
  expect(screen.getAllByText("Done.")).toHaveLength(count);
  expect(screen.queryByText("Not run.")).toBeNull();
});

test("a change that failed is not called applied", async () => {
  show(reportOf("failed", { error: { code: "GEOMETRY_VALIDATION_FAILED", message: "Sample." } }), planOf(2));
  const head = screen.getByRole("button");
  expect(head).toHaveTextContent("The changes were not applied");
  await userEvent.click(head);
  expect(screen.queryByText("Done.")).toBeNull();
});

test("a new part keeps its text, also when it stops half way", () => {
  const ran = (n: number) => ({ executed: NAMES.slice(0, n).map((_, step) => ({ step, operation: "add_pad", operation_id: `op_${step}`, attempt: 1 })) });
  const { unmount } = show(reportOf(null, ran(3)), planOf(3, "add_pad"));
  expect(screen.getByRole("button")).toHaveTextContent("3 steps done");
  unmount();
  show(reportOf(null, { ...ran(1), error: { code: "EXECUTION_FAILED", message: "Sample." } }), planOf(3, "add_pad"));
  expect(screen.getByRole("button")).toHaveTextContent("1 of 3 steps done");
});
