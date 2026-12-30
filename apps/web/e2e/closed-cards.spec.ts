import { expect, test, type Locator, type Page } from "@playwright/test";
import { ARTIFACTS, ASSUMED, DONE, FAILED } from "./chat-fixtures";
import { fontsReady, mockApi, mockConversations } from "./support";

// F59 session 2, rule 3 in a real browser: what is readable without a click. `toBeVisible` on purpose, because `toContainText` also finds folded text.
test.use({ reducedMotion: "reduce", viewport: { width: 1280, height: 1800 } });

/** Values as a real run has them: the place of a hole is two numbers, and a long name. */
const CHECKS = [
  { id: "exp_bbox_x", expected: 120, measured: 120, status: "pass" }, { id: "exp_hole_count", expected: 4, measured: 3, status: "fail" },
  { id: "hole_1_center", expected: [110, 70], measured: [110.02, 70.01], status: "pass" }, { id: "exp_hole_diameter", expected: [110, 70], measured: null, status: "unmeasured" },
];
const longer = (r: typeof DONE) => ({ ...r, view: { ...r.view, report: { ...(r.view.report as object), validated: [{ source: "plan_expectations", status: "warn", checks: CHECKS }] } } });
const CHECKED = longer(ARTIFACTS);
const LONG = { ...longer(DONE), id: "req_long", conversation_id: "conv_long" };

async function open(page: Page, conversation: string) {
  await mockApi(page, { signedIn: true });
  await mockConversations(page, [ASSUMED, DONE, LONG, FAILED, CHECKED]);
  await page.goto(`/c/${conversation}`);
  await fontsReady(page);
}

/** The words themselves lie inside `box` and nothing in it can be scrolled sideways. */
async function readable(words: Locator, box: Locator) {
  await expect(words).toBeVisible();
  const inside = await words.evaluate((el, outer) => {
    const range = document.createRange();
    range.selectNodeContents(el);
    const b = outer!.getBoundingClientRect();
    return [...range.getClientRects()].every((r) => r.left >= b.left && r.right <= b.right);
  }, await box.elementHandle());
  expect(inside, "the words lie inside the box").toBe(true);
  const sideways = await box.evaluate((el) => [el, ...el.querySelectorAll("*")].filter((e) => getComputedStyle(e).overflowX !== "visible" && e.clientWidth > 1 && e.scrollWidth > e.clientWidth).length);
  expect(sideways, "elements that scroll sideways").toBe(0);
}

for (const conversation of ["conv_done", "conv_long"]) test(`at 390 px the whole of "Not measured" is readable in the chat, ${conversation}`, async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, conversation);
  const card = page.getByRole("region", { name: "Validation" });
  await readable(card.getByText("Not measured", { exact: true }), card);
});

test("at 390 px the whole of \"Not measured\" is readable in the Checks tab", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, "conv_art");
  await page.getByRole("button", { name: "Open preview" }).click();
  const panel = page.getByRole("complementary");
  await panel.getByRole("tab", { name: "Checks" }).click();
  await readable(panel.getByText("Not measured", { exact: true }), panel.getByRole("tabpanel"));
  await readable(panel.getByText("Fail", { exact: true }), panel.getByRole("tabpanel"));
});

test("the closed plan shows values, the assumed value and each step; codes open with the keyboard", async ({ page }) => {
  await open(page, "conv_assumed");
  const plan = page.getByRole("region", { name: "Plan" });
  for (const text of ["120.00 mm", "80.00 mm", "10.00 mm", "8.00 mm", "Assumed"]) await expect(plan.getByText(text, { exact: true }).first()).toBeVisible();
  await expect(plan.getByRole("checkbox", { name: "Confirm hole offset from the edges 10.00 mm" })).toBeVisible();
  await expect(plan.getByText("Pad sketch 'base_sketch' by 10 mm.")).toBeVisible();
  await expect(plan.getByText("Plane offset: 0.00 mm")).toBeVisible();
  const code = plan.getByText(/^add_pad ·/);
  await expect(code).toBeHidden();
  await plan.getByText("Show details").focus();
  await page.keyboard.press("Enter");
  await expect(code).toBeVisible();
});

test("the closed error card shows no code until Show details", async ({ page }) => {
  await open(page, "conv_fail");
  const card = page.getByRole("alert");
  await expect(card.getByText("FreeCAD did not respond within 60 s.")).toBeVisible();
  await expect(card.getByText(/EXECUTION_TIMEOUT/)).toBeHidden();
  await card.getByText("Show details").click();
  await expect(card.getByText(/EXECUTION_TIMEOUT · cor_test0001/)).toBeVisible();
});

test("unsent text is there again after the STEP import", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  await page.goto("/");
  const box = page.getByLabel("Describe a part or a change");
  await box.fill("a plate with 4 holes");
  await page.getByRole("button", { name: "Attach" }).click();
  await page.getByRole("menuitem", { name: /^STEP file/ }).click();
  await expect(page).toHaveURL(/import=1|\/projects\//);
  await expect(box).toHaveCount(0);
  await page.goBack();
  await expect(box).toHaveValue("a plate with 4 holes");
});
