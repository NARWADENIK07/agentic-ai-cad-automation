import { existsSync } from "node:fs";
import { expect, test, type Locator, type Page, type Route } from "@playwright/test";
import { apiError, expectSignInPage, fontsReady, mockApi } from "./support";

// F59 session 5: 18 proposed pictures. A picture without an approved baseline is saved to the test output folder and the test
// fails; it never writes a baseline by itself (Playwright would). Baselines come only after the owner has seen them (D-102, point 8).
test.use({ reducedMotion: "reduce", timezoneId: "UTC", locale: "en-US" });

const json = (route: Route, body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const list = (items: unknown[]) => ({ items, next_cursor: null });
const WHEN = "2026-12-10T09:30:00+00:00";
const PROJECT = { id: "proj_1", name: "Plates", description: "", created_at: WHEN, role: "owner", organization_id: "org_test", model: { id: "cloud-1", is_local: false } };
const LOCAL = { provider: "local", model: "local-1", is_local: true };
const ANSWERS: Record<string, unknown> = {
  "/organization": { id: "org_test", name: "Ada's workspace", role: "owner", roles: ["owner", "admin", "engineer", "reviewer", "viewer"], members: [{ user_id: "usr_test", email: "ada@example.com", display_name: "Ada", role: "owner", joined_at: WHEN }, { user_id: "usr_2", email: "vic@example.com", display_name: "Vic", role: "viewer", joined_at: WHEN }] },
  "/projects": list([PROJECT]), "/projects/proj_1": PROJECT, "/projects/proj_1/requests": list([]),
  "/diagnostics": { status: "ok", database: "ok", adapters: ["mock", "freecad_live"], default_adapter: "mock", model: { id: "local-1", is_local: true } },
  "/diagnostics/environment": { status: "NOT READY", failed_checks: 1, warning_checks: 1, checks: [
    { id: "python", name: "Application Python", status: "PASS", version: "3.12.3", executable: "/opt/app/python", message: "Python runs." }, { id: "ollama", name: "Ollama", status: "WARN", message: "No model is installed." },
    { id: "freecad", name: "FreeCAD", status: "FAIL", executable: "/opt/freecad/cmd", message: "FreeCAD was not found." },
  ] },
  "/adapters": list([{ id: "mock", default: true, known: true }, { id: "freecad_live", default: false, known: true, enabled: true, available: false, reason: "No FreeCAD window with the add-on is open." }]),
  "/adapters/mock/capabilities": { adapter_id: "mock", adapter_version: "1", cad_version: "simulated", features: {}, formats: { export: ["FCStd"], import: [] }, operations: { create_box: "native", add_pad: "native", add_hole: "limited", add_loft: "unsupported" }, reasons: { add_hole: "Only round holes.", add_loft: "This version has no loft." } },
  "/projects/proj_1/settings/models": {
    policy: { allow_external: true, provider: "cloud", max_output_tokens: null, daily_budget_usd: 2 }, effective: { provider: "cloud", model: "cloud-1", is_local: false }, server_default: LOCAL, external_allowed_by_server: true, spent_today_usd: 0.5, updated_by: null, updated_at: null,
    choices: [{ name: "local", model: "local-1", is_local: true, configured: true, selectable: true, max_output_tokens: null, price: null }, { name: "cloud", model: "cloud-1", is_local: false, configured: true, selectable: true, max_output_tokens: 1000, price: { input_usd_per_mtok: 2, output_usd_per_mtok: 10, as_of: "2026-12-26" } }],
  },
  "/projects/proj_1/usage": { from: "", to: "", items: [{ day: "2026-12-10", provider: "cloud", model: "cloud-1", is_local: false, calls: 4, failed_calls: 1, input_tokens: 5200, output_tokens: 900, cost_usd: 0.5 }], total: { calls: 4, failed_calls: 1, input_tokens: 5200, output_tokens: 900, cost_usd: 0.5 } },
  "/assistant-tokens": list([{ id: "ast_1", name: "Claude Desktop", organization_id: "org_test", status: "active", created_at: WHEN, expires_at: "2027-03-10T09:30:00+00:00", revoked_at: null, last_used_at: WHEN }, { id: "ast_2", name: "Old laptop", organization_id: "org_test", status: "expired", created_at: WHEN, expires_at: WHEN, revoked_at: null, last_used_at: null }]),
};

async function shoot(what: Page | Locator, name: string) {
  const file = `${name}.png`;
  if (!existsSync(test.info().snapshotPath(file))) {
    await what.screenshot({ path: test.info().outputPath(file) });
    throw new Error(`No approved baseline for ${file}. The picture is in the test output folder, for the owner to look at.`);
  }
  await expect(what as Page).toHaveScreenshot(file);
}

const LOOKS = [["light", 1280], ["dark", 1280], ["light", 390]] as const;
for (const [theme, width] of LOOKS) {
  if (theme === "light") test(`sign-in ${theme} ${width}`, async ({ page }) => {
    await mockApi(page, { theme });
    await page.setViewportSize({ width, height: width === 390 ? 844 : 800 });
    await page.goto("/login");
    await expectSignInPage(page);
    await fontsReady(page);
    await shoot(page, `login-${theme}-${width}`);
  });
  test(`create account ${theme} ${width}`, async ({ page }) => {
    await mockApi(page, { theme });
    await page.setViewportSize({ width, height: width === 390 ? 844 : 800 });
    await page.goto("/register");
    await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
    await fontsReady(page);
    await shoot(page, `register-${theme}-${width}`);
  });
  for (const tab of ["Appearance", "Model", "Assistants", "Organization", "Advanced"]) {
    if (tab === "Appearance" && width !== 390) continue; // settings-*-1280 in screens-visual.spec.ts
    test(`settings, ${tab} ${theme} ${width}`, async ({ page }) => {
      await mockApi(page, { signedIn: true, theme });
      await page.route("**/api/v1/**", (route) => {
        const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
        if (path.startsWith("/auth/")) return route.fallback();
        return path in ANSWERS ? json(route, ANSWERS[path]) : json(route, apiError("NOT_FOUND", "Not found."), 404);
      });
      await page.setViewportSize({ width, height: 2400 });
      await page.goto("/settings");
      await page.getByRole("tab", { name: tab, exact: true }).click();
      if (tab === "Model") await expect(page.getByRole("table", { name: "Model usage" })).toBeVisible();
      if (tab === "Assistants") await expect(page.getByRole("table", { name: "Assistant tokens" })).toBeVisible();
      if (tab === "Organization") await expect(page.getByRole("table", { name: "Members" })).toBeVisible();
      if (tab === "Advanced") {
        await page.getByRole("button", { name: "Check capabilities of Simulated CAD" }).click();
        await expect(page.getByTestId("caps-mock")).toBeVisible();
        await expect(page.getByRole("table", { name: "Environment checks" })).toBeVisible();
      }
      await fontsReady(page);
      await page.mouse.move(0, 0);
      await shoot(page.locator(".page"), `settings-${tab.toLowerCase()}-${theme}-${width}`);
    });
  }
}
