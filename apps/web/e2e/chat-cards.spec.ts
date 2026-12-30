import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { ASKING, ASSUMED, DONE, FAILED, HIGH, PLANNED } from "./chat-fixtures";
import { fontsReady, mockApi, mockConversations } from "./support";

// One light and one dark baseline per card, plus an axe pass on each page. Baselines: `npm run e2e:update`.
test.use({ reducedMotion: "reduce", viewport: { width: 1280, height: 1800 } });

const ALL = [ASKING, PLANNED, ASSUMED, DONE, FAILED, HIGH];

async function open(page: Page, conversation: string, theme: "light" | "dark") {
  await mockApi(page, { signedIn: true, theme });
  await mockConversations(page, ALL);
  await page.goto(`/c/${conversation}`);
  await fontsReady(page);
}

const axe = async (page: Page, label: string) => {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations, `${label}: ${results.violations.map((v) => `${v.id} ${v.nodes[0]?.html.slice(0, 80)}`).join("; ")}`).toEqual([]);
};

const cards: { name: string; conversation: string; card: (p: Page) => Locator; before?: (p: Page) => Promise<void> }[] = [
  { name: "clarification", conversation: "conv_ask", card: (p) => p.getByRole("group", { name: "Question" }) },
  { name: "plan", conversation: "conv_plan", card: (p) => p.getByRole("region", { name: "Plan" }) },
  { name: "plan-assumed", conversation: "conv_assumed", card: (p) => p.getByRole("region", { name: "Plan" }) },
  { name: "validation", conversation: "conv_done", card: (p) => p.getByRole("region", { name: "Validation" }) },
  { name: "tool-steps", conversation: "conv_done", card: (p) => p.locator(".steps"), before: async (p) => void (await p.getByRole("button", { name: /3 steps done/ }).click()) },
  { name: "error", conversation: "conv_fail", card: (p) => p.getByRole("alert") },
];

for (const theme of ["light", "dark"] as const) {
  for (const c of cards) {
    test(`${c.name} card, ${theme}`, async ({ page }) => {
      await open(page, c.conversation, theme);
      await c.before?.(page);
      const card = c.card(page);
      await expect(card).toBeVisible();
      await expect(card).toHaveScreenshot(`${c.name}-${theme}.png`);
      await axe(page, `${c.name} ${theme}`);
    });
  }

  test(`high-risk approval dialog, ${theme}`, async ({ page }) => {
    await open(page, "conv_high", theme);
    await page.getByRole("button", { name: "Approve and run" }).click();
    const dialog = page.getByRole("dialog", { name: "Confirm this high-risk plan" });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Approve and run" })).toBeDisabled();
    await dialog.getByLabel("Document name").fill("mounting_plate");
    await expect(dialog.getByRole("button", { name: "Approve and run" })).toBeEnabled();
    await expect(dialog).toHaveScreenshot(`high-risk-dialog-${theme}.png`);
    await axe(page, `dialog ${theme}`);
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  });
}

test("validation card shows expected, measured, tolerance and an icon plus a word for each result", async ({ page }) => {
  await open(page, "conv_done", "light");
  const card = page.getByRole("region", { name: "Validation" });
  const row = card.getByRole("listitem").filter({ hasText: "Width (Y)" });
  await expect(row.getByText("expected 80, measured 80.00, tolerance ±0.01 mm")).toBeVisible();
  await expect(row.getByText("Pass", { exact: true })).toBeVisible();
  await expect(card.getByRole("listitem").filter({ hasText: "Hole count" }).getByText("Fail", { exact: true })).toBeVisible();
  await expect(card.getByRole("listitem").filter({ hasText: "Hole 1 center" }).getByText("Not measured", { exact: true })).toBeVisible();
  await expect(card.getByTestId("validation-summary")).toHaveText("2 of 4 checks passed · 1 failed · 1 not measured");
  await expect(card.getByText("Geometric checks only. This does not certify the design.")).toBeVisible();
});

test("error card says what happened, why, what next, and offers Retry", async ({ page }) => {
  await open(page, "conv_fail", "light");
  const card = page.getByRole("alert");
  await expect(card).toContainText("FreeCAD did not respond within 60 s.");
  await expect(card).toContainText("Why:");
  await expect(card).toContainText("Next:");
  await card.getByText("Show details").click();
  await expect(card.getByText(/EXECUTION_TIMEOUT/)).toBeVisible();
  await expect(card.getByRole("button", { name: "Retry" })).toBeVisible();
});

test("layout holds at 1024 and 390 px", async ({ page }) => {
  for (const width of [1024, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await open(page, "conv_done", "light");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    expect(overflow, `horizontal overflow at ${width}`).toBe(false);
    await expect(page.getByRole("region", { name: "Validation" })).toBeVisible();
    await expect(page.getByLabel("Describe a part or a change")).toBeVisible();
  }
  await expect(page).toHaveScreenshot("conversation-390-light.png");
});
