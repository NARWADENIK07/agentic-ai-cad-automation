import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import type { Approval } from "../../services/chat-api";
import { useChat } from "../../stores/chat";
import plansJson from "../../test/plans.json";
import { ChatPage } from "./ChatPage";
import { PlanCard } from "./PlanCard";

/* F39 step 4a: the plan card of a whole part. The plans come from the real plan code (tests/agent/web_plans.py); the drafts were hand-written. */
const PLANS = plansJson as unknown as Record<string, Approval>;
const PARTS = ["flange", "enclosure", "shaft", "bracket", "spacer"];
const SENTENCES = [
  "Assumed: the hole is in the center", "Assumed: the hole goes right through",
  "Assumed: the holes of the hole circle go all the way round", "Assumed: the hole circle goes right through",
];

const item = (name: string) => ({ id: "plan-1", kind: "plan" as const, requestId: "req_1", approval: PLANS[name]!, decision: "pending" as const });
function show(name: string) {
  const fns = { onApprove: vi.fn(), onReject: vi.fn(), onEdit: vi.fn() };
  const { container } = render(<ToastProvider><PlanCard item={item(name)} {...fns} /></ToastProvider>);
  return { ...fns, container };
}
const approve = () => screen.getByRole("button", { name: "Approve and run" });
/** The list under a heading of the card. */
const under = (heading: string) => screen.getByRole("heading", { name: heading }).nextElementSibling as HTMLElement;
const line = (name: string) => screen.getByText(name, { exact: true, selector: ".param__name" }).closest("li")!;

describe("assumptions of a whole part", () => {
  it("has one tick for each sentence, and no other", () => {
    show("assumed_flange");
    expect(screen.getAllByRole("checkbox").map((b) => b.closest("label")!.textContent)).toEqual(PLANS.assumed_flange!.plan.assumptions);
    for (const s of SENTENCES) expect(screen.getByRole("checkbox", { name: s })).toBeVisible();
  });
  it("Approve waits for every tick, in any order, and waits again when one is taken back", async () => {
    const { onApprove } = show("assumed_flange");
    for (const s of [...SENTENCES].reverse()) {
      expect(approve()).toBeDisabled();
      expect(screen.getByText("Tick every assumption to approve.")).toBeVisible();
      await userEvent.click(screen.getByRole("checkbox", { name: s }));
    }
    expect(approve()).toBeEnabled();
    expect(screen.queryByText("Tick every assumption to approve.")).toBeNull();
    await userEvent.click(screen.getByRole("checkbox", { name: SENTENCES[1]! }));
    expect(approve()).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: SENTENCES[1]! }));
    await userEvent.click(approve());
    expect(onApprove).toHaveBeenCalledOnce();
  });
  it("says what to do when an assumption is wrong", () => {
    show("assumed_flange");
    expect(screen.getByText("If an assumption is wrong, reject the plan and state it in a new request.")).toBeVisible();
  });
  it("the assumed value is still marked as assumed", () => {
    show("assumed_flange");
    expect(within(line("Full circle of the hole circle")).getByText("Assumed")).toBeVisible();
  });
  it.each(PARTS)("%s assumes nothing: no tick, and Approve is ready", (name) => {
    show(name);
    expect(screen.queryAllByRole("checkbox")).toEqual([]);
    expect(screen.queryByRole("heading", { name: "Assumptions" })).toBeNull();
    expect(approve()).toBeEnabled();
  });
  it("an assumed value without any sentence still has to be ticked", () => {
    const { plan } = PLANS.assumed_flange!;
    render(<ToastProvider><PlanCard item={{ ...item("assumed_flange"), approval: { ...PLANS.assumed_flange!, plan: { ...plan, assumptions: [] } } }} onApprove={vi.fn()} onReject={vi.fn()} onEdit={vi.fn()} /></ToastProvider>);
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
    expect(approve()).toBeDisabled();
  });
  it("shows no ticks after the decision", () => {
    render(<ToastProvider><PlanCard item={{ ...item("assumed_flange"), decision: "approved" }} onApprove={vi.fn()} onReject={vi.fn()} onEdit={vi.fn()} /></ToastProvider>);
    expect(screen.queryAllByRole("checkbox")).toEqual([]);
    for (const s of SENTENCES) expect(screen.getByText(s)).toBeVisible();
  });
});

describe("values in words", () => {
  it.each([...PARTS, "assumed_flange", "crossing_holes"])("%s: every value is shown, and nothing is 'not set'", (name) => {
    const { container } = show(name);
    expect(container).not.toHaveTextContent("not set");
    for (const p of PLANS[name]!.plan.parameters.filter((q) => q.text)) {
      expect(within(line(p.name)).getByText(p.text!)).toBeVisible();
      expect(within(line(p.name)).getByText("You specified")).toBeVisible();
    }
  });
  it("a value that is really missing is still 'not set'", () => {
    const { plan } = PLANS.spacer!;
    const gone = { ...plan, parameters: [{ ...plan.parameters[0]!, value: null }] };
    render(<ToastProvider><PlanCard item={{ ...item("spacer"), approval: { ...PLANS.spacer!, plan: gone } }} onApprove={vi.fn()} onReject={vi.fn()} onEdit={vi.fn()} /></ToastProvider>);
    expect(screen.getByText("not set")).toBeVisible();
  });
});

describe("conventions and expected sizes", () => {
  it.each([["flange", "Convention: first hole on the X axis"], ["shaft", "Convention: keyway on the negative Y axis"]])("%s shows its convention without a tick", (name, text) => {
    show(name);
    expect(within(under("Conventions")).getByText(text)).toBeVisible();
    expect(within(under("Conventions")).queryByRole("checkbox")).toBeNull();
  });
  it("has no such heading without a convention", () => {
    show("bracket");
    expect(screen.queryByRole("heading", { name: "Conventions" })).toBeNull();
  });
  it.each([...PARTS, "assumed_flange", "crossing_holes"])("%s shows all that is expected, without a click", (name) => {
    show(name);
    expect([...under("Expected after the build").children].map((li) => li.textContent)).toEqual(PLANS[name]!.plan.expected_outputs);
    for (const s of PLANS[name]!.plan.expected_outputs) expect(screen.getByText(s)).toBeVisible();
  });
  it("says what could not be worked out", () => {
    show("crossing_holes");
    expect(screen.getByText(/^The holes touch something else\. Their exact walls could not be worked out/)).toBeVisible();
    expect(screen.getByText(/^The volume could not be worked out/)).toBeVisible();
    expect(screen.getByText("Outer size 80 × 50 × 20 mm.")).toBeVisible();
  });
});

describe("Edit window of a whole part", () => {
  const fields = () => within(screen.getByRole("dialog")).getAllByRole("textbox").map((f) => f.closest("label")!.querySelector("span")!.textContent);
  it("offers only the lines that have an effect", async () => {
    show("flange");
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    const offered = PLANS.flange!.plan.parameters.filter((p) => p.source !== "derived" && p.id !== "hole_circle_4_full_circle").map((p) => p.name);
    expect(offered).toHaveLength(18);
    expect(fields()).toEqual(offered);
  });
  it("does not offer an assumed full circle either", async () => {
    show("assumed_flange");
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(fields()).not.toContain("Full circle of the hole circle");
  });
  it("shows the words that count now, and sends only what was changed", async () => {
    const { onEdit } = show("flange");
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    const field = screen.getByLabelText("Thread of the hole circle");
    expect(field).toHaveValue("M8");
    expect(screen.getByLabelText("Place of the hole")).toHaveValue("in the center");
    expect(screen.getByRole("button", { name: "Build new plan" })).toBeDisabled();
    await userEvent.clear(field);
    await userEvent.type(field, "M10");
    await userEvent.click(screen.getByRole("button", { name: "Build new plan" }));
    expect(onEdit).toHaveBeenCalledWith({ hole_circle_4_thread: "M10" });
  });
});

it("ticks belong to one plan: a new plan in the same place starts without any", async () => {
  Element.prototype.scrollIntoView ??= () => {};
  useChat.setState({ items: [item("assumed_flange")], loading: false, open: () => Promise.resolve(), init: () => Promise.resolve() } as never);
  render(<ToastProvider><MemoryRouter initialEntries={["/c/one"]}><Routes><Route path="/c/:conversationId" element={<ChatPage />} /></Routes></MemoryRouter></ToastProvider>);
  for (const s of SENTENCES) await userEvent.click(screen.getByRole("checkbox", { name: s }));
  expect(approve()).toBeEnabled();
  act(() => useChat.setState({ items: [item("assumed_flange_edited")] } as never));
  await waitFor(() => expect(screen.getByText("52.00 mm")).toBeVisible());
  expect(screen.getAllByRole("checkbox").filter((b) => (b as HTMLInputElement).checked)).toEqual([]);
  expect(approve()).toBeDisabled();
});

describe("plate, box and cylinder stay as they are", () => {
  it.each(["plate", "plate_assumed", "box", "cylinder"])("%s has none of the sections of a whole part", (name) => {
    const { container } = show(name);
    for (const h of ["Conventions", "Expected after the build"]) expect(screen.queryByRole("heading", { name: h })).toBeNull();
    expect(container).not.toHaveTextContent("Tick every assumption");
    expect(screen.queryAllByRole("checkbox")).toHaveLength(name === "plate_assumed" ? 1 : 0);
  });
  // Writes the HTML of the cards to a folder outside the project, to compare two states of the code. Off without the variable.
  const out = process.env.CARD_HTML_DIR;
  it.runIf(out)("writes the HTML of each card, its Edit window and its decided state", async () => {
    mkdirSync(out!, { recursive: true });
    const save = (name: string) => writeFileSync(resolve(out!, `${name}.html`), document.body.innerHTML);
    for (const name of ["plate", "plate_assumed", "box", "cylinder"]) {
      const { unmount } = render(<ToastProvider><PlanCard item={item(name)} onApprove={vi.fn()} onReject={vi.fn()} onEdit={vi.fn()} /></ToastProvider>);
      save(name);
      await userEvent.click(screen.getByRole("button", { name: "Edit" }));
      save(`${name}-edit`);
      unmount();
      const decided = render(<ToastProvider><PlanCard item={{ ...item(name), decision: "approved" }} onApprove={vi.fn()} onReject={vi.fn()} onEdit={vi.fn()} /></ToastProvider>);
      save(`${name}-approved`);
      decided.unmount();
    }
  });
});
