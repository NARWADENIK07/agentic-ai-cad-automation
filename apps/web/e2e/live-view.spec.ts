import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mockApi, mockConversations } from "./support";

// F57: the switch "Draw in my FreeCAD window" against a mocked GET /adapters. No picture baselines.
const REASON = "Start FreeCAD with the CAD Studio Live add-on.";
type Live = { enabled: boolean; available: boolean; reason?: string };

async function open(page: Page, live: Live) {
  const sent: unknown[] = [];
  await mockApi(page, { signedIn: true });
  await mockConversations(page, [], (_path, body) => {
    sent.push(body);
    return { id: "req_1", conversation_id: "conv_1", job_id: "job_1" };
  });
  await page.route("**/api/v1/adapters", (route) =>
    route.fulfill({ json: { items: [{ id: "mock", default: true, known: true }, { id: "freecad_live", default: false, known: true, ...live }], next_cursor: null } }),
  );
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  return sent;
}

const toggle = (page: Page) => page.getByRole("switch", { name: "Draw in my FreeCAD window" });

async function send(page: Page) {
  await page.getByLabel("Describe a part or a change").fill("Create a box");
  await page.getByLabel("Describe a part or a change").press("Enter");
}

test("hidden when the server has not switched the live view on", async ({ page }) => {
  const answered = page.waitForResponse("**/api/v1/adapters");
  const sent = await open(page, { enabled: false, available: false, reason: "The live view is not switched on for this server." });
  await answered;
  await expect(toggle(page)).toHaveCount(0);
  await send(page);
  await expect.poll(() => sent.length).toBe(1);
  expect(sent[0]).toMatchObject({ adapter_id: "mock" });
});

test("off with the reason while FreeCAD is closed", async ({ page }) => {
  await open(page, { enabled: true, available: false, reason: REASON });
  await expect(toggle(page)).toBeDisabled();
  await expect(toggle(page)).not.toBeChecked();
  await expect(page.getByText(REASON)).toBeVisible();
  const { violations } = await new AxeBuilder({ page }).include(".composer").analyze();
  expect(violations).toEqual([]);
});

test("on: sends freecad_live and is remembered after a reload", async ({ page }) => {
  const sent = await open(page, { enabled: true, available: true });
  await toggle(page).focus();
  await page.keyboard.press("Space");
  await expect(toggle(page)).toBeChecked();
  await page.reload();
  await expect(toggle(page)).toBeChecked();
  await send(page);
  await expect.poll(() => sent.length).toBe(1);
  expect(sent[0]).toMatchObject({ adapter_id: "freecad_live" });
});
