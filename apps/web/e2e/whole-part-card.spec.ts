import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { fontsReady, mockApi, mockConversations, type MockRequest } from "./support";

// F39 step 4a: the plan card of a whole part. The plans come from the real plan code (tests/agent/web_plans.py); the drafts were hand-written.
test.use({ reducedMotion: "reduce", viewport: { width: 1280, height: 2400 } });

const PLANS = JSON.parse(readFileSync(resolve(import.meta.dirname, "../src/test/plans.json"), "utf8")) as Record<string, { plan: { assumptions: string[]; expected_outputs: string[] } }>;
const NAMES = ["flange", "assumed_flange", "crossing_holes", "enclosure"];
const REQUESTS: MockRequest[] = NAMES.map((name, i) => ({
  id: `req_${name}`, conversation_id: `conv_${name}`, text: `Plan of ${name.replace("_", " ")}`, created_at: `2027-01-02T10:0${i}:00Z`,
  view: { status: "awaiting_approval", awaiting: "approval", job_status: "approval_required", plan: PLANS[name]!.plan, approval: PLANS[name] },
}));

async function open(page: Page, name: string, theme: "light" | "dark" = "light") {
  await mockApi(page, { signedIn: true, theme });
  await mockConversations(page, REQUESTS);
  await page.goto(`/c/conv_${name}`);
  await fontsReady(page);
  const card = page.getByRole("region", { name: "Plan" });
  await expect(card).toBeVisible();
  return card;
}

const PICTURES = [["flange", "light", 1280], ["flange", "dark", 1280], ["assumed_flange", "light", 1280], ["assumed_flange", "dark", 1280], ["assumed_flange", "light", 390]] as const;
for (const [name, theme, width] of PICTURES) {
  test(`picture: ${name}, ${theme}, ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: width === 390 ? 3600 : 2400 }); // the whole card, clear of the input bar
    await expect(await open(page, name, theme)).toHaveScreenshot(`${name.replace("_", "-")}-${theme}-${width}.png`);
  });
}

for (const theme of ["light", "dark"] as const) test(`no accessibility problem, ${theme}`, async ({ page }) => {
  for (const name of ["flange", "assumed_flange"]) {
    await open(page, name, theme);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(violations.map((v) => `${v.id} ${v.nodes[0]?.html.slice(0, 80)}`), name).toEqual([]);
  }
});

test("Approve waits for a tick at each of the four assumptions, also with the keyboard", async ({ page }) => {
  const card = await open(page, "assumed_flange");
  const approve = card.getByRole("button", { name: "Approve and run" });
  await expect(card.getByRole("checkbox")).toHaveCount(4);
  for (const sentence of PLANS.assumed_flange!.plan.assumptions) {
    await expect(approve).toBeDisabled();
    await card.getByRole("checkbox", { name: sentence }).focus();
    await page.keyboard.press("Space");
  }
  await expect(approve).toBeEnabled();
});

test("crossing holes: what could not be worked out is readable before the approval", async ({ page }) => {
  const card = await open(page, "crossing_holes");
  for (const sentence of PLANS.crossing_holes!.plan.expected_outputs) await expect(card.getByText(sentence, { exact: true })).toBeVisible();
  await expect(card.getByText(/could not be worked out/)).toHaveCount(2);
});

test("nothing is cut off or scrolls sideways at 390 px, also in the long card", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const name of NAMES) {
    const card = await open(page, name);
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), name).toBe(false);
    const out = await card.evaluate((el) => [...el.querySelectorAll("li, p, label, .param__value")].filter((e) => e.getClientRects().length > 0 && e.getBoundingClientRect().right > el.getBoundingClientRect().right + 1).length);
    expect(out, name).toBe(0);
    for (const box of await card.getByRole("checkbox").all()) expect((await box.boundingBox())!.width, "a tick box keeps its size").toBe(20);
  }
});
