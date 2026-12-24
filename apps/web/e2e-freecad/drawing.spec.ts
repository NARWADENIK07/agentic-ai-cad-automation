import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

// The whole flow of F33 on a real FreeCAD, with the plate of examples/mounting_plate. The example itself builds the part.
test.use({ reducedMotion: "reduce", viewport: { width: 1280, height: 900 } });
const root = resolve(import.meta.dirname, "../../..");
const folder = process.env.CADSTUDIO_REAL_RUN!;
const python = process.env.PYTHON ?? resolve(root, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const example = JSON.parse(readFileSync(resolve(root, "examples/mounting_plate/input.json"), "utf8")) as { email: string; password: string; project: string };
const SLOW = { timeout: 240_000 };

interface Sheet {
  revision: { id: string; number: number };
  layout: Record<string, [number, number]>;
  layout_frames: Record<string, { size_mm: [number, number]; room_mm: { left: number; bottom: number; right: number; top: number } }>;
  layout_area: [number, number, number, number];
  scale: { drawn: string };
  title_block: Record<string, string>;
  validation: { status: string; checks: { id: string; status: string; message?: string }[] };
}

const facts: Record<string, unknown> = {};
const picture = async (page: Page, name: string, height = 2600) => {
  await page.setViewportSize({ width: 1280, height });
  await page.locator(".page").screenshot({ path: resolve(folder, `${name}.png`) });
  await page.setViewportSize({ width: 1280, height: 900 });
};
const coord = (page: Page, name: string, axis: "x" | "y") => page.getByLabel(`${name} ${axis} (mm)`, { exact: true });
const preview = (page: Page) => page.getByRole("img", { name: /^Drawing / });
const next = async (page: Page, n: number) => {
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByRole("heading", { name: new RegExp(`^Step ${n} of 6`) })).toBeFocused();
};
const save = async (page: Page, format: string) => {
  await page.getByRole("button", { name: `Export ${format}`, exact: true }).click();
  const coming = page.waitForEvent("download", SLOW);
  await page.getByRole("button", { name: `Download ${format}`, exact: true }).click(SLOW);
  const file = await coming;
  const path = resolve(folder, file.suggestedFilename());
  await file.saveAs(path);
  return path;
};

test("examples/mounting_plate: wizard, preview, export and editor on a real FreeCAD", async ({ page }) => {
  const ran = execFileSync(python, ["examples/mounting_plate/run.py", "--base-url", "http://127.0.0.1:8766"], { cwd: root, encoding: "utf8", timeout: 300_000 });
  expect(ran).toContain("mounting_plate: ok");

  // The account of the example, through the sign-in form.
  await page.goto("/login");
  await page.getByLabel("Email").fill(example.email);
  await page.getByLabel("Password", { exact: true }).fill(example.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).not.toHaveURL(/login/);
  const login = await (await page.request.post("/api/v1/auth/login", { data: { email: example.email, password: example.password } })).json();
  const headers = { Authorization: `Bearer ${login.access_token}` };
  const projects = (await (await page.request.get("/api/v1/projects", { headers })).json()).items as { id: string; name: string }[];
  const project = projects.find((p) => p.name === example.project)!.id;
  const read = async () => (await (await page.request.get(`/api/v1/projects/${project}/documents/plate_original_drw/sheet`, { headers })).json()) as Sheet;

  // Wizard.
  await page.goto(`/projects/${project}/documents/plate_original`);
  await page.getByRole("link", { name: "Create drawing" }).click();
  await expect(page.getByRole("list", { name: "Measured on the part" })).toContainText("120 × 80 × 10 mm", SLOW);
  await picture(page, "real-1-wizard-revision");
  await next(page, 2);
  await expect(page.getByRole("radio", { name: "First-angle (suggested)" })).toBeChecked();
  await next(page, 3);
  await picture(page, "real-2-wizard-sheet");
  await next(page, 4);
  facts.proposals = await page.getByRole("checkbox").evaluateAll((all) => all.map((c) => (c.closest("label") ?? c).textContent?.trim()));
  await picture(page, "real-3-wizard-views");
  await next(page, 5);
  for (const [label, value] of [["Title", "Mounting plate"], ["Drawing number", "SAMPLE-001"], ["Revision", "A"], ["Legal owner", "Sample organization"], ["Creator", "Sample user"], ["Document type", "Part drawing"], ["Date of issue", "2026-12-24"]] as const) await page.getByLabel(`${label} (required)`).fill(value);
  await page.getByRole("button", { name: "Add a note" }).click();
  await page.getByLabel("Note 1", { exact: true }).fill("Remove burrs and sharp edges.");
  await next(page, 6);
  await picture(page, "real-4-wizard-check");
  const began = Date.now();
  await page.getByRole("button", { name: "Create drawing" }).click();
  await expect(page.getByTestId("wizard-progress")).toHaveAttribute("data-state", "running", SLOW);
  await picture(page, "real-5-wizard-progress");
  await expect(page).toHaveURL(/\/documents\/plate_original_drw$/, SLOW);
  facts.create_seconds = Math.round((Date.now() - began) / 1000);

  // The drawing, and what independent checks measured on it.
  await expect(preview(page)).toBeVisible(SLOW);
  const made = await read();
  facts.first = { validation: made.validation.status, checks: made.validation.checks.length, not_passed: made.validation.checks.filter((c) => c.status !== "pass"), layout: made.layout, frames: made.layout_frames, area: made.layout_area };
  writeFileSync(resolve(folder, "facts.json"), JSON.stringify(facts, null, 2));
  await picture(page, "real-6-drawing", 3200);
  expect(made.validation.status).not.toBe("fail");
  expect(made.validation.checks.filter((c) => c.status === "fail")).toEqual([]);

  // Exports. The dimensions are read off the PDF by another program.
  const pdf = await save(page, "PDF");
  const text = execFileSync("pdftotext", ["-layout", pdf, "-"], { encoding: "utf8" });
  writeFileSync(resolve(folder, "pdf.txt"), text);
  for (const value of ["120.00", "80.00", "10.00", "110.00", "70.00", "4× Ø8", "Mounting plate", "SAMPLE-001"]) expect(text).toContain(value);
  for (const format of ["SVG", "DXF", "FCStd"]) await save(page, format);

  // Editor: a position the page marks is refused by the server on real geometry, and a free one is accepted.
  await page.getByRole("link", { name: "Edit drawing" }).click();
  await expect(page.getByRole("button", { name: /^Move Isometric:/ })).toBeVisible(SLOW);
  await picture(page, "real-7-editor");
  const frame = made.layout_frames.isometric!;
  const area = made.layout_area;
  const edge = area[2] - frame.size_mm[0] / 2 - frame.room_mm.right; // the center at which the reserved box ends on the edge
  const [, y] = made.layout.isometric!;
  const answers: object[] = [];
  const tries = [
    { name: "on top of the top view", x: made.layout.top![0], y: made.layout.top![1], marked: true },
    { name: "1 mm over the right edge", x: edge + 1, y, marked: true },
    { name: "36 mm to the left and 59 mm down, in free space", x: 300.12345, y: 80.98765, marked: false },
  ];
  for (const t of tries) {
    await coord(page, "Isometric", "x").fill(String(t.x));
    await coord(page, "Isometric", "y").fill(String(t.y));
    const marked = await page.getByTestId("may-refuse").isVisible();
    const answer = page.waitForResponse((r) => r.request().method() === "PUT" && r.url().endsWith("/layout"), SLOW);
    if (!t.marked) await page.getByLabel("Material").fill("S235JR");
    if (!t.marked) await picture(page, "real-9-editor-changes");
    await page.getByRole("button", { name: "Apply", exact: true }).click();
    const got = await answer;
    answers.push({ ...t, page_marks_it: marked, status: got.status(), message: got.status() === 202 ? "accepted" : (await got.json()).error.message });
    facts.positions = answers;
    writeFileSync(resolve(folder, "facts.json"), JSON.stringify(facts, null, 2));
    if (t.marked) {
      await expect(page.getByRole("alert")).toBeVisible();
      if (t === tries[0]) await picture(page, "real-8-editor-refused");
    }
  }
  expect(answers).toMatchObject([{ page_marks_it: true, status: 422 }, { page_marks_it: true, status: 422 }, { page_marks_it: false, status: 202 }]);
  await page.getByRole("link", { name: "Open the drawing" }).click(SLOW);
  await expect(preview(page)).toBeVisible(SLOW);
  const moved = await read();
  expect(moved.revision.number).toBe(2);
  // The server stores a center rounded to 0.001 mm: `_place` in engineering/drawing_engine/sheet_layout.py.
  expect(moved.layout.isometric).toEqual([300.123, 80.988]);
  expect(moved.layout.front).toEqual(made.layout.front);
  expect(moved.title_block.material).toBe("S235JR");
  expect(moved.validation.checks.filter((c) => c.status === "fail")).toEqual([]);
  await picture(page, "real-10-moved", 3200);

  // Another scale, a hidden view, and the PDF of the new revision.
  await page.getByRole("link", { name: "Edit drawing" }).click();
  await page.getByLabel("Scale").selectOption("1:2");
  await page.getByTestId("view-left").getByRole("checkbox", { name: "On the sheet" }).uncheck();
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await page.getByRole("link", { name: "Open the drawing" }).click(SLOW);
  await expect(preview(page)).toHaveAccessibleName(/scale 1:2/, SLOW);
  const last = await read();
  facts.last = { revision: last.revision.number, scale: last.scale.drawn, layout: last.layout, validation: last.validation.status, not_passed: last.validation.checks.filter((c) => c.status !== "pass") };
  writeFileSync(resolve(folder, "facts.json"), JSON.stringify(facts, null, 2));
  expect(last.layout.left).toBeUndefined();
  expect(last.validation.checks.filter((c) => c.status === "fail")).toEqual([]);
  await picture(page, "real-11-scale", 3200);
  const second = execFileSync("pdftotext", ["-layout", await save(page, "PDF"), "-"], { encoding: "utf8" });
  for (const value of ["120.00", "80.00", "4× Ø8", "S235JR", "1:2"]) expect(second).toContain(value);
});
