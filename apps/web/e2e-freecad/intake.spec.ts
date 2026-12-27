import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

// The acceptance of F34: a scanned PDF to a validated plate on a real FreeCAD, only through the browser.
test.use({ reducedMotion: "reduce", viewport: { width: 1280, height: 900 } });
const root = resolve(import.meta.dirname, "../../..");
const folder = process.env.CADSTUDIO_REAL_RUN!;
const python = process.env.PYTHON ?? resolve(root, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const SLOW = { timeout: 180_000 };

interface Body {
  solid_count: number;
  volume_mm3: number;
  bounding_box_mm: { size: number[] };
  holes: { diameter_mm: number; center_mm: number[] }[];
}

test("a scanned drawing becomes a plate that measures as the person confirmed", async ({ page }) => {
  await page.goto("/register");
  await page.getByLabel("Name").fill("Ada");
  await page.getByLabel("Email").fill("scan@example.com");
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: /create account|register|sign up/i }).click();
  await expect(page.getByRole("heading", { level: 1, name: "What are we designing today?" })).toBeVisible();

  const started = Date.now();
  await page.getByTestId("drawing-file").setInputFiles(resolve(root, "tests/fixtures/drawing_intake/flagship_plate_scan.pdf"));
  await expect(page.getByTestId("attached")).toHaveAttribute("data-state", "ready", { timeout: 60_000 });
  const readSeconds = (Date.now() - started) / 1000;
  await page.getByRole("button", { name: "Send" }).click();

  const card = page.getByRole("group", { name: "Values from the drawing" });
  await card.getByRole("button", { name: "Millimetres (mm)" }).click();
  await expect(card.getByText("7 values need your decision")).toBeVisible();
  await expect(card.getByRole("img", { name: /^Drawing / })).toBeVisible();
  const go = card.getByRole("button", { name: "Continue" });
  const rows = card.locator(".intake__values > .values > li");
  await expect(rows).toHaveCount(7);
  let conflicts = 0;
  for (let i = 0; i < 7; i++) {
    await expect(go).toBeDisabled();
    const row = rows.nth(i);
    const conflict = (await row.getByText("Conflict").count()) > 0;
    conflicts += Number(conflict);
    if (conflict) await expect(row.getByRole("radio", { name: "Confirm" })).toHaveCount(0);
    await row.getByRole("radio", { name: conflict ? "Reject" : "Confirm" }).check();
  }
  expect(conflicts).toBe(2);
  await card.locator("summary").click();
  const other = (text: string) => card.locator("details li").filter({ hasText: `“${text}”` });
  await other("80.00").getByLabel("Used as").selectOption({ label: "Plate width" });
  await other("10.00").last().getByLabel("Used as").selectOption({ label: "Plate thickness" });
  await page.setViewportSize({ width: 1280, height: 1800 });
  await page.screenshot({ path: resolve(folder, "scan-1-card.png") });
  await go.click();

  await expect(page.getByRole("group", { name: "Question" })).toBeVisible();
  for (const [field, value] of [["hole_count", "4"], ["hole_edge_offset", "10 mm"], ["hole_reference", "corner"]] as const) await page.locator(`input[id$="-${field}"]`).fill(value);
  await page.getByRole("button", { name: "Answer" }).click();
  const plan = page.getByRole("region", { name: "Plan" });
  await expect(plan).toBeVisible();
  const lines = (await plan.locator(".param").allTextContents()).map((t) => t.replace(/\s+/g, " "));
  await page.screenshot({ path: resolve(folder, "scan-2-plan.png") });
  for (const line of lines) expect(line).not.toMatch(/Assumed|Extracted/);
  await plan.getByRole("button", { name: "Approve and run" }).click();
  await expect(page.getByRole("log").getByText(/Saved as revision r0001/)).toBeVisible(SLOW);
  await expect(page.getByRole("region", { name: "Validation" })).toBeVisible();
  await page.screenshot({ path: resolve(folder, "scan-3-result.png") });

  // The saved file, measured by a FreeCAD process that knows nothing of the run.
  const find = "import pathlib,sys; print(*[p for p in pathlib.Path(sys.argv[1]).rglob('*.FCStd')], sep='\\n')";
  const files = execFileSync(python, ["-c", find, resolve(folder, "ws/store")], { encoding: "utf8" }).trim().split("\n");
  expect(files).toHaveLength(1);
  const body = JSON.parse(execFileSync(python, [resolve(root, "tests/e2e/measure_revision.py"), files[0]!, resolve(folder, "check")], { cwd: root, encoding: "utf8", timeout: 180_000 })) as Body;
  writeFileSync(resolve(folder, "facts.json"), JSON.stringify({ readSeconds, lines, file: files[0], body }, null, 2));
  expect(body.solid_count).toBe(1);
  [120, 80, 10].forEach((mm, i) => expect(body.bounding_box_mm.size[i]).toBeCloseTo(mm, 2));
  expect(body.holes).toHaveLength(4);
  for (const hole of body.holes) expect(hole.diameter_mm).toBeCloseTo(6, 2);
  const at = body.holes.map((h) => `${h.center_mm[0]!.toFixed(1)},${h.center_mm[1]!.toFixed(1)}`).sort();
  expect(at).toEqual(["10.0,10.0", "10.0,70.0", "110.0,10.0", "110.0,70.0"]);
  expect(Math.abs(body.volume_mm3 - (120 * 80 * 10 - 4 * Math.PI * 9 * 10))).toBeLessThan(1);
});
