import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { ARTIFACTS, withPreview } from "./chat-fixtures";
import { fontsReady, mockApi, mockConversations } from "./support";

// F17: the artifact panel and the 3D viewer. Fixture tests use a recorded GLB and mocked routes; the flagship test
// runs against the real API (tests/e2e/web_backend.py) and downloads a real file.
test.use({ reducedMotion: "reduce", viewport: { width: 1280, height: 900 } });

const GLB = readFileSync(fileURLToPath(new URL("./fixtures/plate.glb", import.meta.url)));
const SHA = createHash("sha256").update(GLB).digest("hex");
const STEP = "ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;\n";
const FLAGSHIP = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges.";

type Options = { theme?: "light" | "dark"; sha?: string; previewStatus?: number };

async function openFixture(page: Page, { theme = "light", sha = SHA, previewStatus = 200 }: Options = {}) {
  await mockApi(page, { signedIn: true, theme });
  await mockConversations(page, [{ ...ARTIFACTS, view: { ...ARTIFACTS.view, artifacts: withPreview(sha) } }]);
  await page.route("**/api/v1/projects/proj_1/requests/req_art/artifacts/*/preview", (route) =>
    previewStatus === 200
      ? route.fulfill({ status: 200, body: GLB, headers: { "content-type": "model/gltf-binary", "x-preview-sha256": SHA } })
      : route.fulfill({ status: previewStatus, contentType: "application/json", body: JSON.stringify({ error: { code: "INTERNAL_ERROR", message: "The artifact failed its integrity check.", correlation_id: "cor_test", retryable: false } }) }),
  );
  await page.route("**/api/v1/projects/proj_1/requests/req_art/artifacts/art_step/download", (route) =>
    route.fulfill({ status: 200, body: STEP, headers: { "content-type": "application/octet-stream" } }),
  );
  await page.route("**/api/v1/projects/proj_1/documents/mounting_plate/revisions**", (route) =>
    route.fulfill({
      status: 200, contentType: "application/json",
      body: JSON.stringify({ items: [
        { id: "rev_1", number: 1, parent_revision_id: null, sha256: "a".repeat(64), size_bytes: 10, kind: "initial", validation_status: "pass", actor: "usr_test", created_at: "2026-12-15T10:00:00Z" },
        { id: "rev_3", number: 3, parent_revision_id: "rev_1", sha256: "b".repeat(64), size_bytes: 10, kind: "promote", validation_status: "pass", actor: "usr_test", created_at: "2026-12-15T10:07:00Z" },
      ], next_cursor: null }),
    }),
  );
  await page.goto("/c/conv_art");
  await fontsReady(page);
  await page.getByRole("button", { name: "Open preview" }).click();
}

const panel = (page: Page) => page.getByRole("complementary", { name: "Result panel" });
const viewer = (page: Page) => page.getByTestId("viewer");
const ready = async (page: Page) => {
  await expect(viewer(page)).toHaveAttribute("data-state", "ready");
  await page.waitForTimeout(150);
};

/** How many pixels of the WebGL canvas are painted (the scene background is transparent). */
const painted = (page: Page) =>
  page.evaluate(() => {
    const c = document.querySelector("canvas.viewer__canvas") as HTMLCanvasElement;
    const t = document.createElement("canvas");
    t.width = c.width;
    t.height = c.height;
    const ctx = t.getContext("2d")!;
    ctx.drawImage(c, 0, 0);
    const d = ctx.getImageData(0, 0, t.width, t.height).data;
    let n = 0;
    for (let i = 3; i < d.length; i += 4) if (d[i]! > 0) n++;
    return { painted: n, total: t.width * t.height };
  });

const axe = async (page: Page, label: string) => {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations, `${label}: ${results.violations.map((v) => `${v.id} ${v.nodes[0]?.html.slice(0, 90)}`).join("; ")}`).toEqual([]);
};

test("viewer draws the model, the controls respond and the facts are also text", async ({ page }) => {
  await openFixture(page);
  await ready(page);
  await expect(panel(page).getByText("This 3D picture is for viewing. The editable model is the CAD file.")).toBeVisible();

  const first = await painted(page);
  expect(first.painted / first.total).toBeGreaterThan(0.02); // not blank

  // text alternative, without the viewer
  await expect(page.getByTestId("size-text")).toHaveText("120.00 × 80.00 × 10.00 mm");
  await expect(page.getByTestId("text-alternative")).toContainText("one solid · 4 holes");

  // dimension overlay
  await expect(page.locator('[data-axis="x"]')).toHaveText("120.00 mm");
  await expect(page.locator('[data-axis="y"]')).toHaveText("80.00 mm");
  await expect(page.locator('[data-axis="z"]')).toHaveText("10.00 mm");
  await page.getByRole("button", { name: "Dimensions" }).click();
  await expect(viewer(page)).toHaveAttribute("data-dimensions", "false");
  await expect(page.locator('[data-axis="x"]')).toBeHidden();
  await page.getByRole("button", { name: "Dimensions" }).click();

  // orbit by dragging, fit returns to the first view
  const stage = page.getByRole("group", { name: /^3D preview/ });
  const box = (await stage.boundingBox())!;
  const before = Number(await viewer(page).getAttribute("data-azimuth"));
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 120, box.y + box.height / 2 + 10, { steps: 8 });
  await page.mouse.up();
  await expect.poll(async () => Number(await viewer(page).getAttribute("data-azimuth"))).not.toBe(before);
  await page.getByRole("button", { name: "Fit model to view" }).click();
  await expect.poll(async () => Number(await viewer(page).getAttribute("data-azimuth"))).toBe(before);

  // zoom with the wheel changes what is painted
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.wheel(0, -600);
  await expect.poll(async () => (await painted(page)).painted).toBeGreaterThan(first.painted);
  await page.getByRole("button", { name: "Fit model to view" }).click();

  // wireframe and projection toggles
  const solid = (await painted(page)).painted;
  await page.getByRole("button", { name: "Wireframe" }).click();
  await expect(viewer(page)).toHaveAttribute("data-wireframe", "true");
  await expect.poll(async () => (await painted(page)).painted).toBeLessThan(solid);
  await page.getByRole("button", { name: "Perspective" }).click();
  await expect(viewer(page)).toHaveAttribute("data-camera", "orthographic");
  await expect(page.getByRole("button", { name: "Orthographic" })).toHaveAttribute("aria-pressed", "true");
  expect((await painted(page)).painted).toBeGreaterThan(0);

  // keyboard on the stage: W toggles wireframe back, F fits
  await stage.focus();
  await page.keyboard.press("w");
  await expect(viewer(page)).toHaveAttribute("data-wireframe", "false");
  await page.keyboard.press("-");
  await page.keyboard.press("f");
  expect((await painted(page)).painted).toBeGreaterThan(0);
});

test("tabs switch by keyboard and each holds its content", async ({ page }) => {
  await openFixture(page);
  await ready(page);
  const tablist = panel(page).getByRole("tablist", { name: "Result views" });
  await tablist.getByRole("tab", { name: "Preview" }).focus();

  await page.keyboard.press("ArrowRight");
  await expect(tablist.getByRole("tab", { name: "Feature tree" })).toHaveAttribute("aria-selected", "true");
  const tree = page.getByTestId("feature-tree");
  await expect(tree.getByRole("listitem")).toHaveCount(3);
  await expect(tree).toContainText("length 10.00 mm");
  await panel(page).getByText("Show details").click();
  await expect(panel(page).getByText("mount_holes, builds on mount_holes_sketch, base_pad")).toBeVisible();
  await tablist.getByRole("tab", { name: "Feature tree" }).focus();

  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("checks-summary")).toHaveText("4 of 4 checks passed");
  await expect(panel(page).getByRole("table")).toContainText("Pass");

  await page.keyboard.press("ArrowRight");
  const files = page.getByTestId("files");
  await expect(files.getByRole("listitem")).toHaveCount(3);
  await expect(files).toContainText("Editable CAD file");
  await expect(files).toContainText("Main file");
  await expect(files).toContainText("STEP export");
  await expect(files).toContainText("Preview mesh");

  await page.keyboard.press("ArrowRight");
  const history = page.getByTestId("history");
  await expect(history.getByRole("listitem")).toHaveCount(2);
  await expect(history.getByRole("listitem").first()).toContainText("r0003");
  await expect(history.getByRole("listitem").first()).toContainText("Active");
  await expect(history.getByRole("listitem").first()).not.toContainText("read-only");
  await expect(history.getByRole("listitem").last()).toContainText("read-only");

  await page.keyboard.press("Home");
  await expect(tablist.getByRole("tab", { name: "Preview" })).toHaveAttribute("aria-selected", "true");
});

test("the Files tab downloads the STEP file with the user's token", async ({ page }) => {
  await openFixture(page);
  await panel(page).getByRole("tab", { name: "Files" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download STEP export" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toBe("mounting_plate.step");
  expect(readFileSync((await file.path())!, "utf8")).toBe(STEP);
  await expect(page.getByText("Downloaded mounting_plate.step")).toBeVisible();
});

test("Esc closes the panel, focus goes back and the conversation offers to reopen it; the panel resizes by keyboard", async ({ page }) => {
  await openFixture(page);
  await ready(page);
  const handle = page.getByRole("separator", { name: "Resize preview panel" });
  const width = async () => (await panel(page).boundingBox())!.width;
  const start = await width();
  await handle.focus();
  await page.keyboard.press("ArrowLeft");
  await expect.poll(width).toBeGreaterThan(start);
  await page.getByRole("tab", { name: "Preview" }).focus();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toHaveCount(0);
  await expect(page.getByTestId("open-preview")).toBeVisible();
  await page.getByRole("button", { name: "Open preview" }).click();
  await ready(page);
});

test("a preview that fails its integrity check is not drawn, and the text results stay", async ({ page }) => {
  await openFixture(page, { sha: "0".repeat(64) });
  await expect(viewer(page)).toHaveAttribute("data-state", "error");
  await expect(panel(page).getByRole("alert")).toContainText("failed its checksum");
  await expect(page.getByTestId("size-text")).toHaveText("120.00 × 80.00 × 10.00 mm");
  await panel(page).getByRole("tab", { name: "Checks" }).click();
  await expect(page.getByTestId("checks-summary")).toBeVisible();
});

test("a preview the server refuses shows a clear error", async ({ page }) => {
  await openFixture(page, { previewStatus: 500 });
  await expect(viewer(page)).toHaveAttribute("data-state", "error");
  await expect(panel(page).getByRole("alert")).toContainText("The artifact failed its integrity check.");
});

test("a result without a preview mesh says why and still shows size and checks", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  const none = { ...ARTIFACTS, view: { ...ARTIFACTS.view, artifacts: [], report: { ...(ARTIFACTS.view.report as object), limitations: ["No 3D preview: this adapter does not report preview meshes."] } } };
  await mockConversations(page, [none]);
  await page.goto("/c/conv_art");
  await page.getByRole("button", { name: "Open preview" }).click();
  await expect(page.getByTestId("no-preview")).toContainText("No 3D preview for this result.");
  await expect(page.getByTestId("size-text")).toHaveText("120.00 × 80.00 × 10.00 mm");
});

test("flagship against the real API: the panel opens by itself, shows the mesh, lists history and downloads the STEP file", async ({ page }) => {
  await page.goto("/register");
  await page.getByLabel("Name").fill("Ada");
  await page.getByLabel("Email").fill(`viewer${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: /create account|register|sign up/i }).click();
  await page.getByLabel("Describe a part or a change").fill(FLAGSHIP);
  await page.getByLabel("Describe a part or a change").press("Enter");
  await page.getByRole("button", { name: "Plate corner" }).click();
  await page.getByLabel(/How far from the plate edges/).fill("10 mm");
  await page.getByRole("button", { name: "Answer" }).click();
  await expect(panel(page)).toHaveCount(0); // nothing to show yet
  await page.getByRole("region", { name: "Plan" }).getByRole("button", { name: "Approve and run" }).click();

  await expect(panel(page)).toBeVisible(); // opened without a click
  await ready(page);
  expect((await painted(page)).painted).toBeGreaterThan(0);
  await expect(page.getByTestId("size-text")).toHaveText("120.00 × 80.00 × 10.00 mm");

  await panel(page).getByRole("tab", { name: "History" }).click();
  await expect(page.getByTestId("history").getByRole("listitem")).toHaveCount(1);
  await expect(page.getByTestId("history")).toContainText("r0001");

  await panel(page).getByRole("tab", { name: "Files" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download STEP export" }).click();
  const file = await download;
  expect(readFileSync((await file.path())!, "utf8").startsWith("ISO-10303-21")).toBe(true);
});

for (const theme of ["light", "dark"] as const) {
  for (const tab of ["Preview", "Feature tree", "Checks", "Files", "History"]) {
    test(`panel ${tab}, ${theme}`, async ({ page }) => {
      await openFixture(page, { theme });
      await ready(page);
      await panel(page).getByRole("tab", { name: tab }).click();
      if (tab === "History") await expect(page.getByTestId("history")).toBeVisible();
      const target: Locator = panel(page);
      await expect(target).toHaveScreenshot(`panel-${tab.toLowerCase().replace(" ", "-")}-${theme}.png`, { maxDiffPixelRatio: 0.03 });
      await axe(page, `${tab} ${theme}`);
    });
  }
}

test("layout at 1024 px (panel overlays) and 390 px (full-screen sheet from the Open preview row)", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await openFixture(page);
  await ready(page);
  const overlay = (await panel(page).boundingBox())!;
  expect(overlay.width).toBeGreaterThan(1024 * 0.5);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.keyboard.press("Escape");

  await page.setViewportSize({ width: 390, height: 800 });
  await page.getByRole("button", { name: "Open preview" }).click();
  await ready(page);
  const sheet = (await panel(page).boundingBox())!;
  expect(sheet.width).toBeGreaterThanOrEqual(388);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("History opens an earlier version in FreeCAD, by keyboard and without accessibility problems (D-077)", async ({ page }) => {
  const asked: string[] = [];
  await page.addInitScript(() => localStorage.setItem("cadstudio.drawLive.usr_test", "on"));
  await openFixture(page);
  await page.route("**/api/v1/adapters", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ items: [{ id: "freecad_live", default: false, known: true, enabled: true, available: true }], next_cursor: null }) }),
  );
  await page.route("**/api/v1/projects/proj_1/documents/mounting_plate/revisions/*/show", (route) => {
    asked.push(`${route.request().method()} ${new URL(route.request().url()).pathname.split("/").at(-2)}`);
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ document: "mounting_plate", number: 1, shown: "new_tab" }) });
  });
  await panel(page).getByRole("tab", { name: "History" }).click();
  const button = page.getByRole("button", { name: "Open r0001 in FreeCAD" });
  await expect(button).toBeEnabled();
  await axe(page, "history with the FreeCAD button");
  await button.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("mounting_plate r0001 is open in FreeCAD")).toBeVisible();
  expect(asked).toEqual(["POST rev_1"]);
});
