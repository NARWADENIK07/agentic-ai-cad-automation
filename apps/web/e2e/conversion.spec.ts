import AxeBuilder from "@axe-core/playwright";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { fontsReady } from "./support";

// F22 flow against the real API (tests/e2e/web_backend.py): STEP import as geometry only, recognized features, conversion export.
test.use({ reducedMotion: "reduce", viewport: { width: 1280, height: 1800 } });

const PASSWORD = "correct horse battery";
const STEP = "ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;\n";
let n = 0;

function fcstd(): Buffer {
  // The smallest zip that passes the API's content check (one stored entry).
  const name = Buffer.from("Document.xml");
  const body = Buffer.from("<Document/>");
  const le16 = (v: number) => Buffer.from([v & 255, (v >> 8) & 255]);
  const le32 = (v: number) => Buffer.from([v & 255, (v >>> 8) & 255, (v >>> 16) & 255, (v >>> 24) & 255]);
  let c = ~0;
  for (const b of body) {
    c ^= b;
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1;
  }
  const crc = ~c >>> 0;
  const local = Buffer.concat([Buffer.from([0x50, 0x4b, 3, 4, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]), le32(crc), le32(body.length), le32(body.length), le16(name.length), le16(0), name, body]);
  const central = Buffer.concat([Buffer.from([0x50, 0x4b, 1, 2, 20, 0, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]), le32(crc), le32(body.length), le32(body.length), le16(name.length), le16(0), le16(0), le16(0), le16(0), le32(0), le32(0), name]);
  const end = Buffer.concat([Buffer.from([0x50, 0x4b, 5, 6, 0, 0, 0, 0, 1, 0, 1, 0]), le32(central.length), le32(local.length), le16(0)]);
  return Buffer.concat([local, central, end]);
}

async function seed(request: APIRequestContext) {
  const email = `conv${Date.now()}${n++}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: "Ada" } });
  const login = await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  const headers = { Authorization: `Bearer ${login.access_token}` };
  const project = (await (await request.post("/api/v1/projects", { data: { name: "Imports" }, headers })).json()).id as string;
  return { project, headers, refresh: login.refresh_token as string };
}

async function open(page: Page, refresh: string, theme: "light" | "dark", path: string) {
  await page.addInitScript(([token, mode]) => {
    if (sessionStorage.getItem("seeded")) return;
    localStorage.setItem("cadstudio.refresh", token as string);
    localStorage.setItem("cadstudio.theme", mode as string);
    sessionStorage.setItem("seeded", "1");
  }, [refresh, theme]);
  await page.goto(path);
  await fontsReady(page);
}

const axe = async (page: Page, label: string) => {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations, `${label}: ${results.violations.map((v) => `${v.id} ${v.nodes[0]?.html.slice(0, 80)}`).join("; ")}`).toEqual([]);
};

for (const theme of ["light", "dark"] as const) {
  test(`an imported STEP is labelled geometry only, lists recognized features as not original, and exports with its limits (${theme})`, async ({ page, request }) => {
    const { project, headers, refresh } = await seed(request);
    const up = await request.post(`/api/v1/projects/${project}/documents/part/import?format=step`, {
      data: Buffer.from(STEP), headers: { ...headers, "Content-Type": "application/octet-stream" } });
    expect(up.status(), await up.text()).toBe(201);
    expect((await up.json()).provenance.feature_history).toBe("none");

    await open(page, refresh, theme, `/projects/${project}/documents/part`);
    const label = page.getByTestId("geometry-only");
    await expect(label).toContainText("Geometry only");
    await expect(label).toContainText("no feature history");
    await expect(label.getByText("Recognized, not original")).toBeVisible();
    await expect(label.getByText("Hole ⌀6 mm (low confidence)")).toBeVisible();
    await expect(label).toContainText("2 faces were not recognized (Cone 2).");
    await axe(page, `document page ${theme}`);

    await page.getByRole("button", { name: "Export as STL" }).click();
    const result = page.getByTestId("export-result");
    await expect(result).toContainText("Approximate (mesh): passed");
    await expect(result).toContainText("Loses:");
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download STL" }).click();
    expect((await download).suggestedFilename()).toBe("part.stl");
    await axe(page, `export result ${theme}`);
  });
}

test("the import dialog explains geometry-only files and a corrupt file shows the error and creates nothing", async ({ page, request }) => {
  const { project, refresh } = await seed(request);
  await open(page, refresh, "light", `/projects/${project}`);
  await page.getByRole("button", { name: "Import document" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.locator('input[type="file"]').setInputFiles({ name: "bracket.step", mimeType: "application/octet-stream", buffer: Buffer.from("this is not a step file") });
  await expect(dialog.getByTestId("geometry-note")).toContainText("geometry only");
  await dialog.getByRole("button", { name: "Import" }).click();
  await expect(dialog.getByRole("alert")).toContainText("not a valid STEP file");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText("No documents yet")).toBeVisible();

  await page.getByRole("button", { name: "Import document" }).click();
  const again = page.getByRole("dialog");
  await again.locator('input[type="file"]').setInputFiles({ name: "bracket.step", mimeType: "application/octet-stream", buffer: Buffer.from(STEP) });
  await again.getByRole("button", { name: "Import" }).click();
  await expect(page.getByRole("link", { name: "bracket" })).toBeVisible();
});

test("a native FreeCAD document shows no geometry-only label but can still be exported", async ({ page, request }) => {
  const { project, headers, refresh } = await seed(request);
  const up = await request.post(`/api/v1/projects/${project}/documents/part/import`, { data: fcstd(), headers: { ...headers, "Content-Type": "application/octet-stream" } });
  expect(up.status(), await up.text()).toBe(201);
  await open(page, refresh, "light", `/projects/${project}/documents/part`);
  await expect(page.getByRole("button", { name: "Export as STEP" })).toBeVisible();
  await expect(page.getByTestId("geometry-only")).toHaveCount(0);
});
