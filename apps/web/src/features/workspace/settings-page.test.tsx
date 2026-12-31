import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useProjects } from "../../stores/projects";
import { SettingsPage } from "./Settings";
import { ORG, PROJECT, fail, list, serve, show } from "./fake-server";

// F59 session 5 (D-102). `toBeVisible` on purpose: folded text is in the document too.
// The helpers find a tab by its old or its new name, so a test fails for what it checks and not for the name of a tab.
const LOCAL = { id: "local-1", is_local: true };
const CLOUD = { id: "cloud-1", is_local: false };
const HEALTH = { status: "ok", database: "ok", adapters: ["freecad"], default_adapter: "freecad", model: LOCAL };
const ADAPTERS = list([
  { id: "freecad", default: true, known: true },
  { id: "freecad_live", default: false, known: true, enabled: true, available: false, reason: "No FreeCAD window with the add-on is open." },
  { id: "bridge", default: false, known: false, available: false },
  { id: "later_cad", default: false, known: false },
]);
const CAPS = {
  adapter_id: "freecad", adapter_version: "9.8.7", cad_version: "1.1.4", features: {}, formats: { export: ["STEP"], import: ["FCStd"] },
  operations: { create_box: "native", add_pad: "native", add_hole: "limited", add_loft: "unsupported", add_rib: "later_level" },
  reasons: { add_hole: "Only round holes.", add_loft: "This version has no loft." },
};
const ENV = {
  status: "NOT READY", failed_checks: 1, warning_checks: 1,
  checks: [
    { id: "python", name: "Application Python", status: "PASS", version: "3.12.3", executable: "/opt/app/python", message: "Python runs." },
    { id: "ollama", name: "Ollama", status: "WARN", message: "No model is installed." },
    { id: "freecad", name: "FreeCAD", status: "FAIL", message: "FreeCAD was not found.", executable: "/opt/freecad/cmd" },
  ],
};
const ADMINS_ONLY = /shown to admins/;
const CONSENT = "The text of every request in this project is sent to the model provider and handled under its terms, also requests from other members and connected assistants. Everything written in a request is sent, including names and values. The web app and the server do not send your answers to clarifying questions, earlier messages, CAD files, drawings, images, text read from drawings or passages from your reference documents.";

afterEach(() => vi.unstubAllGlobals());

async function open(tab: RegExp | null, routes: Record<string, unknown> = {}, role = "owner") {
  const asked = serve({
    "/organization": { ...ORG, role, roles: ["owner", "admin", "engineer", "reviewer", "viewer"] },
    "/projects": list([{ ...PROJECT, role }]), "/projects/proj_1": { ...PROJECT, role, model: LOCAL }, "/diagnostics": HEALTH, "/diagnostics/environment": ENV,
    "/adapters": ADAPTERS, "/adapters/freecad/capabilities": CAPS, "/assistant-tokens": list([]), ...routes,
  });
  useProjects.setState({ items: [], loaded: false, currentId: null }); // here, not after a test: a page that is still open would load again
  show("/settings", "/settings", <SettingsPage />);
  if (tab) await userEvent.click(screen.getByRole("tab", { name: tab }));
  return asked;
}
const STATUS = /^(Advanced|Diagnostics)$/;
const CAD = /^(Advanced|CAD systems)$/;
const asksForAdminData = (asked: string[]) => asked.filter((a) => a.startsWith("/diagnostics/environment"));

describe("the tabs", () => {
  it("everyday settings come first, technical ones are under Advanced", async () => {
    await open(null);
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Appearance", "Model", "Assistants", "Organization", "Advanced"]);
    await userEvent.click(screen.getByRole("tab", { name: "Advanced" }));
    expect(await screen.findByRole("heading", { name: "CAD systems" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "Server status" })).toBeVisible();
  });
  it("Appearance explains what Match system does", async () => {
    await open(null);
    expect(screen.getByText(/follows the light or dark setting of your computer/)).toBeVisible();
  });
});

/** The server refuses these details to everybody else (`require_admin`, backend/app/api/v1/system.py); this is only what is displayed. */
describe("the role", () => {
  it("while it is loading: loading, and nothing that is decided by the role", async () => {
    const asked = await open(STATUS, { "/organization": () => new Promise(() => undefined) });
    expect(await screen.findByText(/Database/)).toBeVisible(); // the open part has arrived
    expect(screen.queryByText(ADMINS_ONLY)).not.toBeInTheDocument();
    expect(screen.getAllByRole("status", { name: "Loading" })[0]).toBeVisible();
    expect(screen.queryByRole("table", { name: "Environment checks" })).not.toBeInTheDocument();
    expect(asksForAdminData(asked)).toEqual([]);
  });
  it("when it could not be loaded: the error with Retry, and nothing that is decided by the role", async () => {
    const asked = await open(STATUS, { "/organization": fail(500, "INTERNAL_ERROR", "The organization could not be read.") });
    expect(await screen.findByText(/Database/)).toBeVisible();
    expect(screen.queryByText(ADMINS_ONLY)).not.toBeInTheDocument();
    expect(await screen.findByText(/The organization could not be read\./)).toBeVisible();
    expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
    expect(screen.queryByRole("table", { name: "Environment checks" })).not.toBeInTheDocument();
    expect(asksForAdminData(asked)).toEqual([]);
  });
  it.each(["engineer", "reviewer", "viewer"])("%s: a sentence says who sees the details, and they are not asked for", async (role) => {
    const asked = await open(STATUS, {}, role);
    expect(await screen.findByText(ADMINS_ONLY)).toBeVisible();
    expect(screen.queryByText(/FreeCAD was not found/)).not.toBeInTheDocument();
    expect(asksForAdminData(asked)).toEqual([]);
  });
  it.each(["owner", "admin"])("%s: the details are there", async (role) => {
    await open(STATUS, {}, role);
    expect(await screen.findByText(/FreeCAD was not found\./)).toBeVisible();
  });
});

describe("server status", () => {
  it("a failed check and a warning are readable, with their messages", async () => {
    await open(STATUS);
    expect(await screen.findByText(/FreeCAD was not found\./)).toBeVisible();
    expect(screen.getByText(/No model is installed\./)).toBeVisible();
    expect(screen.getByText("Fail")).toBeVisible();
    expect(screen.getByText("Warning")).toBeVisible();
    expect(screen.getByText(/1 failed/)).toBeVisible();
  });
  it("failed checks come first, then warnings", async () => {
    await open(STATUS);
    const table = await screen.findByRole("table", { name: "Environment checks" });
    expect(within(table).getAllByRole("rowheader").map((r) => r.textContent)).toEqual(["FreeCAD", "Ollama", "Application Python"]);
  });
  it("program paths are behind Show details", async () => {
    await open(STATUS);
    await screen.findByRole("table", { name: "Environment checks" });
    for (const path of [/\/opt\/freecad\/cmd/, /\/opt\/app\/python/]) expect(screen.getByText(path)).not.toBeVisible();
  });
});

describe("CAD systems", () => {
  it("have plain names, and an unknown one keeps its id in sight", async () => {
    await open(CAD);
    const box = within(await screen.findByRole("list", { name: /CAD (adapters|systems)/ }));
    expect(box.getByText("later_cad")).toBeVisible();
    expect(box.getByText("FreeCAD")).toBeVisible();
    expect(box.queryByText("freecad_live")).not.toBeInTheDocument();
  });
  it("one that is not available says so, with the reason of the server", async () => {
    await open(CAD);
    const box = within(await screen.findByRole("list", { name: /CAD (adapters|systems)/ }));
    expect(box.getAllByText("Not available")).toHaveLength(2);
    for (const label of box.getAllByText("Not available")) expect(label).toBeVisible();
    expect(box.getByText(/No FreeCAD window with the add-on is open\./)).toBeVisible();
  });
  const probe = async () => {
    await open(CAD);
    await userEvent.click(await screen.findByRole("button", { name: /^Check capabilities of FreeCAD$/i }));
    return within(await screen.findByTestId("caps-freecad"));
  };
  it("limited, unsupported and unknown support stay in sight, with the reasons", async () => {
    const caps = await probe();
    for (const text of [/^limited$/i, /^unsupported$/i, /later_level/, /Only round holes\./, /This version has no loft\./, /1\.1\.4/, /STEP/]) expect(caps.getByText(text)).toBeVisible();
  });
  it("full support is a count; its operation codes and the adapter version are behind Show details", async () => {
    const caps = await probe();
    expect(caps.getByText(/2 operations are fully supported/)).toBeVisible();
    expect(caps.getByText(/create_box/)).not.toBeVisible();
    expect(caps.getByText(/9\.8\.7/)).not.toBeVisible();
  });
});

/**
 * Where the text goes. Evidence for the two new sentences:
 * - "on the server's computer": `is_loopback_url`, llm_gateway/providers/ollama.py (local = an address on the computer of the server).
 * - "no request text to a cloud model provider": `test_the_server_gate_wins`, tests/api/test_model_policy.py.
 */
describe("the model", () => {
  const project = (model: unknown, role = "engineer") => ({ "/projects/proj_1": { ...PROJECT, role, model } });
  it("an engineer reads that this project uses a cloud model, also when the default of the server is local", async () => {
    await open(/^Model$/, project(CLOUD), "engineer");
    expect(await screen.findByText("Cloud model")).toBeVisible();
    expect(screen.getByText("cloud-1")).toBeVisible();
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings.indexOf("Server default")).toBeGreaterThan(headings.findIndex((h) => h?.includes("Plates")));
  });
  it("when the model of the project cannot be read, it says so", async () => {
    await open(/^Model$/, { "/projects/proj_1": fail(500, "INTERNAL_ERROR", "The project could not be read.") }, "engineer");
    expect(await screen.findByText(/The project could not be read\./)).toBeVisible();
  });
  it("never says that requests stay on this computer; local means the computer of the server", async () => {
    await open(/^Model$/, project(LOCAL), "engineer");
    expect((await screen.findAllByText("Local model"))[0]).toBeVisible();
    expect(screen.queryByText(/this computer/)).not.toBeInTheDocument();
    expect(screen.getAllByText(/a model program on the server's computer/)[0]).toBeVisible();
  });
  const SETTINGS = {
    policy: { allow_external: false, provider: null, max_output_tokens: null, daily_budget_usd: null }, effective: { provider: "local", model: "local-1", is_local: true },
    server_default: { provider: "local", model: "local-1", is_local: true }, external_allowed_by_server: true, spent_today_usd: 0, updated_by: null, updated_at: null,
    choices: [{ name: "cloud", model: "cloud-1", is_local: false, configured: false, selectable: true, max_output_tokens: 1000, price: { input_usd_per_mtok: 2, output_usd_per_mtok: 10, as_of: "2026-12-26" } }],
  };
  const USAGE = { from: "", to: "", items: [], total: { calls: 0, failed_calls: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0 } };
  const owner = (settings: object) => open(/^Model$/, { ...project(LOCAL, "owner"), "/projects/proj_1/settings/models": settings, "/projects/proj_1/usage": USAGE });
  it("switched off: promises only what the server gate does", async () => {
    await owner({ ...SETTINGS, external_allowed_by_server: false });
    expect(await screen.findByText(/switched off on this server/)).toBeVisible();
    expect(screen.queryByText(/nothing leaves/)).not.toBeInTheDocument();
    expect(screen.getByText(/the app sends no request text to a cloud model provider/)).toBeVisible();
  });
  it("a cloud model: the consent text word for word, the missing key, the budget and the price note", async () => {
    await owner(SETTINGS);
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Model" }), "cloud");
    expect(screen.getByText(CONSENT)).toBeVisible(); // changes only after the owner has seen both texts (D-102, point 3)
    for (const text of [/no API key for this model/, /the provider's invoice counts/, /I may share this project's request text/]) expect(screen.getByText(text)).toBeVisible();
    expect(screen.getByLabelText(/Daily budget/)).toBeVisible();
  });
});

describe("the organization", () => {
  it("an owner reads that a person needs an account first", async () => {
    await open(/^Organization$/);
    const table = await screen.findByRole("table", { name: "Members" });
    expect(within(table).getByText("vic@example.com")).toBeVisible();
    expect(screen.getByText(/must create an account before you can add them/)).toBeVisible();
  });
  it("a viewer reads the members and their roles, without controls", async () => {
    await open(/^Organization$/, {}, "viewer");
    const table = await screen.findByRole("table", { name: "Members" });
    expect(within(table).getAllByText("Engineer")[0]).toBeVisible();
    await waitFor(() => expect(screen.queryByRole("combobox")).not.toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Add member" })).not.toBeInTheDocument();
  });
});
