import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuditPage } from "./Audit";
import { ADA, ORG, PROJECT, STRANGER, VIC, WHEN, fail, list, member, serve, show } from "./fake-server";

// F59 session 3: what happened in plain words and by whom. What the app does not know stays visible and can be filtered.
afterEach(() => vi.unstubAllGlobals());
const P = "/projects/proj_1";
const HASH = "c".repeat(64);
let n = 0;
const row = (kind: string, data: object = {}, actor = ADA) => ({ id: `aud_${n++}`, timestamp: WHEN, kind, actor, request_id: null, data });
const open = async (rows: unknown, routes: Record<string, unknown> = {}) => {
  const asked = serve({ [P]: PROJECT, "/organization": ORG, [`${P}/audit`]: Array.isArray(rows) ? list(rows) : rows, ...routes });
  show(`${P}/audit`, "/projects/:projectId/audit", <AuditPage />);
  await screen.findByRole("table", { name: "Audit events" });
  return asked;
};
const table = () => screen.getByRole("table", { name: "Audit events" });

describe("events", () => {
  it.each([
    ["document.rollback", { document: "plate", new_number: 3 }, "Rolled back a document"],
    ["document.export", { document: "plate", format: "STEP" }, "Exported a document"],
    ["approval_decided", { decision: "approved" }, "Approved a plan"],
    ["approval_decided", { decision: "rejected" }, "Rejected a plan"],
    ["approval_decided", { decision: "auto_approved" }, "Plan approved automatically by the rules"],
    ["operation_attempt", { ok: true }, "Ran a step"],
    ["operation_attempt", { ok: false }, "A step failed"],
    ["run_finished", { status: "completed" }, "Finished a run"],
    ["run_finished", { status: "failed" }, "A run failed"],
    ["validation", { status: "fail" }, "Checked the result: Fail"],
    ["change.failed", {}, "A change failed"],
    ["revision_promoted", { number: 2 }, "Saved a revision"],
  ])("%s %j reads as '%s'", async (kind, data, text) => {
    await open([row(kind, data)]);
    expect(await within(table()).findByText(text)).toBeVisible();
    expect(within(table()).getByText(kind)).not.toBeVisible(); // the code is in the details
  });
  it("shows an event it does not know with its code, without a click", async () => {
    await open([row("a_later.event")]);
    expect(await within(table()).findByText("Other: a_later.event")).toBeVisible();
  });
  it("shows every value, also the fifth and one it does not know; only ids, hashes and codes are folded", async () => {
    await open([row("change.create", { change_id: `chg_${"d".repeat(32)}`, document: "plate", parameter: "diameter", new_value_mm: 10, outcome: "ok", something_new: "blue", report_hash: HASH, base: `rev_${"e".repeat(32)}`, code: "SOME_CODE", nested: { limit: 5 } })]);
    for (const text of ["plate", "diameter", "10", "ok", "blue", "5"]) expect(await within(table()).findByText(text)).toBeVisible();
    for (const text of [HASH, "SOME_CODE", new RegExp(`rev_e+`), /chg_d+/]) expect(within(table()).getByText(text)).not.toBeVisible();
    await userEvent.click(within(table()).getByText("Show details"));
    for (const text of [HASH, "SOME_CODE", new RegExp(`rev_e+`), /chg_d+/]) expect(within(table()).getByText(text)).toBeVisible();
  });
});

describe("people", () => {
  it("names members; anyone else is unknown with a short id, and the full id is in the details", async () => {
    await open([row("plan_created", {}, VIC), row("plan_created", {}, STRANGER), row("approval_decided", { decision: "auto_approved" }, "policy")]);
    expect(await within(table()).findByText("Vic")).toBeVisible();
    expect(within(table()).getByText("Unknown person (usr_2c9d4e1f…)")).toBeVisible();
    expect(within(table()).getByText("The approval rules")).toBeVisible();
    expect(within(table()).getByText(STRANGER)).not.toBeVisible();
  });
  it("adds the e-mail when two members have the same name", async () => {
    await open([row("plan_created")], { "/organization": { ...ORG, members: [member(ADA, "Ada", "ada@example.com"), member(VIC, "Ada", "ada2@example.com")] } });
    expect(await within(table()).findByText("Ada (ada@example.com)")).toBeVisible();
  });
  it("works without the member list", async () => {
    await open([row("plan_created", {}, STRANGER)], { "/organization": fail(403, "PERMISSION_DENIED") });
    expect(await within(table()).findByText("Unknown person (usr_2c9d4e1f…)")).toBeVisible();
    expect(within(table()).getByText("Wrote a plan")).toBeVisible();
  });
});

describe("filters", () => {
  const what = () => screen.getByRole("combobox", { name: "What happened" });
  const who = () => screen.getByRole("combobox", { name: "Who" });
  const apply = () => userEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  it("asks the server for the chosen event and person", async () => {
    const asked = await open([row("plan_created")]);
    await within(who()).findByRole("option", { name: "Vic" });
    await userEvent.selectOptions(what(), "Rolled back a document");
    await userEvent.selectOptions(who(), "Vic");
    await apply();
    await waitFor(() => expect(asked.at(-1)).toContain("kind=document.rollback"));
    expect(asked.at(-1)).toContain(`actor=${VIC}`);
  });
  it("Other / unknown finds events the app does not know, also on a later page, and hides the others", async () => {
    await open((q: URLSearchParams) => (q.get("cursor") ? list([row("a_later.event"), row("plan_created")]) : list([row("plan_created")], "next")));
    await userEvent.selectOptions(what(), "Other / unknown");
    await apply();
    expect(await screen.findByText("Other: a_later.event")).toBeVisible();
    expect(within(table()).queryByText("Wrote a plan")).not.toBeInTheDocument();
  });
  it("Other / unknown finds people the app does not know", async () => {
    await open([row("plan_created", {}, VIC), row("revision_promoted", {}, STRANGER)]);
    await within(who()).findByRole("option", { name: "Vic" });
    await userEvent.selectOptions(who(), "Other / unknown");
    await apply();
    await waitFor(() => expect(within(table()).queryByText("Vic")).not.toBeInTheDocument());
    expect(within(table()).getByText("Unknown person (usr_2c9d4e1f…)")).toBeVisible();
  });
  const state = () => screen.getByTestId("search-state");
  const endless = (q: URLSearchParams) => list([row("a_later.event", { page: q.get("cursor") ?? "0" })], `c${Number((q.get("cursor") ?? "c0").slice(1)) + 1}`);
  it("says that the list is not complete when the log is longer than one search, and goes on where it stopped", async () => {
    const asked = await open(endless);
    await userEvent.selectOptions(what(), "Other / unknown");
    await apply();
    await waitFor(() => expect(state()).toHaveTextContent("This list is not complete. Only the newest 20 events were searched, older ones were not."));
    expect(state()).toBeVisible();
    expect(screen.queryByText(/complete:/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Search older events" }));
    await waitFor(() => expect(state()).toHaveTextContent("Only the newest 40 events were searched"));
    expect(asked.filter((a) => a.includes("cursor=c20"))).toHaveLength(1);
    expect(within(table()).getAllByRole("row")).toHaveLength(41);
  });
  it("does not say that nothing matches when only a part was searched", async () => {
    await open((q: URLSearchParams) => list([row("plan_created")], `c${Number((q.get("cursor") ?? "c0").slice(1)) + 1}`));
    await userEvent.selectOptions(what(), "Other / unknown");
    await apply();
    await waitFor(() => expect(state()).toHaveTextContent("This list is not complete."));
    expect(screen.queryByText(/^No events match/)).not.toBeInTheDocument();
  });
  it("says that the list is not complete when reading breaks off, keeps what was found, and Retry goes on", async () => {
    let broken = true;
    await open((q: URLSearchParams) => (!q.get("cursor") ? list([row("a_later.event")], "next") : broken ? fail(500, "INTERNAL_ERROR", "The log could not be read.") : list([row("another.event")])));
    await userEvent.selectOptions(what(), "Other / unknown");
    await apply();
    await waitFor(() => expect(state()).toHaveTextContent("This list is not complete. Only the newest event was searched"));
    expect(screen.getByRole("alert")).toHaveTextContent("The log could not be read.");
    expect(within(table()).getByText("Other: a_later.event")).toBeVisible();
    broken = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await within(table()).findByText("Other: another.event")).toBeVisible();
    expect(within(table()).getByText("Other: a_later.event")).toBeVisible();
    expect(state()).toHaveTextContent("The search is complete: all 2 events were searched.");
  });
  it("says that members look unknown when the member list cannot be read", async () => {
    await open([row("plan_created", {}, VIC)], { "/organization": fail(403, "PERMISSION_DENIED") });
    expect(await screen.findByText("The list of members could not be read, so other people are shown as unknown.")).toBeVisible();
  });
  it("without a filter, says that older events are not shown yet", async () => {
    await open(() => list([row("plan_created")], "next"));
    expect(await screen.findByText("Older events are not shown yet.")).toBeVisible();
  });
  it("says so when no event is unknown", async () => {
    await open([row("plan_created")]);
    await userEvent.selectOptions(what(), "Other / unknown");
    await apply();
    expect(await screen.findByText(/^No events match\./)).toBeVisible();
  });
});
