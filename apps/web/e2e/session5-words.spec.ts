import { expect, test, type Locator, type Page, type Route } from "@playwright/test";
import { apiError, fontsReady, mockApi } from "./support";

// F59 session 5 (D-102) in a real browser: what the settings, sign-in and create account say without a click, at 1280 and 390 px.
// `toBeVisible` on purpose, because `toContainText` also finds folded text. No picture is taken here.
test.use({ reducedMotion: "reduce" });

const json = (route: Route, body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const list = (items: unknown[]) => ({ items, next_cursor: null });
const WHEN = "2026-12-10T09:30:00+00:00";
const WIDTHS = [1280, 390];
const CONSENT = "The text of every request in this project is sent to the model provider and handled under its terms, also requests from other members and connected assistants. Everything written in a request is sent, including names and values. The web app and the server do not send your answers to clarifying questions, earlier messages, CAD files, drawings, images, text read from drawings or passages from your reference documents.";
const REASON = "No FreeCAD window with the add-on is open.";
const ENV = {
  status: "NOT READY", failed_checks: 1, warning_checks: 1,
  checks: [
    { id: "python", name: "Application Python", status: "PASS", version: "3.12.3", executable: "/opt/app/python", message: "Python runs." },
    { id: "ollama", name: "Ollama", status: "WARN", message: "No model is installed." },
    { id: "freecad", name: "FreeCAD", status: "FAIL", executable: "/opt/freecad/cmd", message: "FreeCAD was not found." },
  ],
};
const CAPS = { adapter_id: "mock", adapter_version: "9.8.7", cad_version: "simulated", features: {}, formats: { export: ["FCStd"], import: [] }, operations: { create_box: "native", add_hole: "limited" }, reasons: { add_hole: "Only round holes." } };
const MODELS = {
  policy: { allow_external: false, provider: null, max_output_tokens: null, daily_budget_usd: null }, effective: { provider: "local", model: "local-1", is_local: true },
  server_default: { provider: "local", model: "local-1", is_local: true }, external_allowed_by_server: true, spent_today_usd: 0, updated_by: null, updated_at: null,
  choices: [{ name: "cloud", model: "cloud-1", is_local: false, configured: false, selectable: true, max_output_tokens: 1000, price: { input_usd_per_mtok: 2, output_usd_per_mtok: 10, as_of: "2026-12-26" } }],
};
const TOKEN = { id: "ast_1", name: "Claude", organization_id: "org_test", status: "expired", created_at: WHEN, expires_at: WHEN, revoked_at: null, last_used_at: null };

type Answers = Record<string, unknown>;
async function settings(page: Page, width: number, { role = "owner", more = {} as Answers } = {}) {
  const asked: string[] = [];
  await page.setViewportSize({ width, height: 900 });
  await mockApi(page, { signedIn: true });
  await page.route("**/api/v1/**", (route) => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    if (path.startsWith("/auth/")) return route.fallback();
    asked.push(path);
    const project = { id: "proj_1", name: "Plates", description: "", created_at: WHEN, role, organization_id: "org_test", model: { id: "local-1", is_local: true } };
    const answers: Answers = {
      "/organization": { id: "org_test", name: "Ada's workspace", role, roles: ["owner", "admin", "engineer", "reviewer", "viewer"], members: [{ user_id: "usr_test", email: "ada@example.com", display_name: "Ada", role, joined_at: WHEN }, { user_id: "usr_2", email: "a.very.long.address.of.vic@example.com", display_name: "Vic", role: "viewer", joined_at: WHEN }] },
      "/projects": list([project]), "/projects/proj_1": project, "/projects/proj_1/requests": list([]),
      "/diagnostics": { status: "ok", database: "ok", adapters: ["mock"], default_adapter: "mock", model: { id: "local-1", is_local: true } }, "/diagnostics/environment": ENV,
      "/adapters": list([{ id: "mock", default: true, known: true }, { id: "freecad_live", default: false, known: true, enabled: true, available: false, reason: REASON }]), "/adapters/mock/capabilities": CAPS,
      "/projects/proj_1/settings/models": MODELS, "/projects/proj_1/usage": { from: "", to: "", items: [], total: { calls: 0, failed_calls: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0 } },
      "/assistant-tokens": list([TOKEN]), ...more,
    };
    if (!(path in answers)) return json(route, apiError("NOT_FOUND", "Not found."), 404);
    const answer = answers[path];
    if (answer === "never") return undefined; // the server has not answered yet
    return answer === "fails" ? json(route, apiError("INTERNAL_ERROR", "The organization could not be read."), 500) : json(route, answer);
  });
  await page.goto("/settings");
  await fontsReady(page);
  return asked;
}
/** By the old or the new name, so a test fails for what it checks; the names have a test of their own. */
const tab = (page: Page, name: RegExp) => page.getByRole("tab", { name }).click();
const STATUS = /^(Advanced|Diagnostics)$/;
const CAD = /^(Advanced|CAD systems)$/;

/** Visible, and not cut off at the side by the window or by a box that scrolls or hides. */
async function readable(what: Locator) {
  await expect(what).toBeVisible();
  const problem = await what.evaluate((el) => {
    const r = el.getBoundingClientRect();
    if (r.left < 0 || r.right > window.innerWidth) return `outside the window: ${r.left} to ${r.right} of ${window.innerWidth}`;
    for (let box = el.parentElement; box && box !== document.body; box = box.parentElement) {
      const b = box.getBoundingClientRect();
      if (getComputedStyle(box).overflowX !== "visible" && (r.left < b.left - 1 || r.right > b.right + 1)) return `cut off by ${box.className || box.tagName}`;
    }
    return "";
  });
  expect(problem, String(what)).toBe("");
}

for (const width of WIDTHS) {
  test(`role still loading at ${width} px: loading, no sentence and no request for admins`, async ({ page }) => {
    const asked = await settings(page, width, { more: { "/organization": "never" } });
    await tab(page, STATUS);
    await expect(page.getByText(/Database/)).toBeVisible();
    await expect(page.getByText(/shown to admins/)).toHaveCount(0);
    await expect(page.getByRole("status", { name: "Loading" }).first()).toBeVisible();
    expect(asked).not.toContain("/diagnostics/environment");
  });
  test(`role could not be loaded at ${width} px: the error, no sentence and no request for admins`, async ({ page }) => {
    const asked = await settings(page, width, { more: { "/organization": "fails" } });
    await tab(page, STATUS);
    await expect(page.getByText(/Database/)).toBeVisible();
    await expect(page.getByText(/shown to admins/)).toHaveCount(0);
    await readable(page.getByRole("alert").filter({ hasText: "The organization could not be read." }));
    expect(asked).not.toContain("/diagnostics/environment");
  });
  test(`server status at ${width} px: failed checks and warnings are readable, paths are folded`, async ({ page }) => {
    await settings(page, width);
    await tab(page, STATUS);
    for (const text of ["FreeCAD was not found.", "No model is installed."]) await readable(page.getByText(text));
    await readable(page.getByText("Fail", { exact: true }));
    await expect(page.getByText(/\/opt\/freecad\/cmd/)).toBeHidden();
  });
  test(`CAD systems at ${width} px: limits and what is not available are readable, codes are folded`, async ({ page }) => {
    await settings(page, width);
    await tab(page, CAD);
    await page.getByRole("button", { name: /^Check capabilities of (mock|Simulated CAD)$/ }).click();
    await readable(page.getByText("Only round holes."));
    await readable(page.getByText(REASON));
    await expect(page.getByText(/create_box/)).toBeHidden();
  });
  test(`model at ${width} px: the consent text and what is missing are readable`, async ({ page }) => {
    await settings(page, width);
    await tab(page, /^Model$/);
    await page.getByRole("combobox", { name: "Model" }).selectOption("cloud");
    await readable(page.getByText(CONSENT));
    await readable(page.getByText(/no API key for this model/));
    await expect(page.getByText(/this computer/)).toHaveCount(0);
  });
  test(`assistants at ${width} px: what a token may not do and that it is expired`, async ({ page }) => {
    await settings(page, width);
    await tab(page, /^Assistants$/);
    await readable(page.getByText(/Its token cannot approve/));
    await readable(page.getByText("Expired", { exact: true }));
    await readable(page.getByText(/Anyone who has a token can use it/));
  });
  test(`organization at ${width} px: the role of every member can be read and changed`, async ({ page }) => {
    await settings(page, width);
    await tab(page, /^Organization$/);
    await readable(page.getByLabel("Role of a.very.long.address.of.vic@example.com"));
  });
  for (const path of ["login", "register"]) test(`${path} at ${width} px: one sentence, nothing cut off`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await mockApi(page);
    await page.goto(`/${path}`);
    await readable(page.getByLabel("Password"));
    await readable(page.getByRole("button"));
    await readable(page.getByText("Describe a part in plain words and get a CAD file."));
  });
}

test("the tabs, with the keyboard: arrows, Home and End", async ({ page }) => {
  await settings(page, 1280);
  await page.getByRole("tab", { name: "Appearance" }).focus();
  for (const [key, name] of [["ArrowRight", "Model"], ["ArrowRight", "Assistants"], ["ArrowRight", "Organization"], ["ArrowRight", "Advanced"], ["Home", "Appearance"], ["End", "Advanced"]] as const) {
    await page.keyboard.press(key);
    await expect(page.getByRole("tab", { name, exact: true })).toBeFocused();
    await expect(page.getByRole("tab", { name, exact: true })).toHaveAttribute("aria-selected", "true");
  }
});

test("a failed sign-in: the sentence is readable, the reference number is one click away", async ({ page }) => {
  await mockApi(page, { loginError: true });
  await page.goto("/login");
  await page.getByLabel("Email").fill("ada@example.com");
  await page.getByLabel("Password").fill("wrong");
  await page.keyboard.press("Enter");
  await readable(page.getByText(/Email or password is not correct/));
  await expect(page.getByText(/cor_test/)).toBeHidden();
  await page.getByText("Show details").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText(/cor_test/)).toBeVisible();
});
