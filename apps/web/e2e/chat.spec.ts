import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mockApi, mockConversations } from "./support";

// Flagship flow against the real API (tests/e2e/web_backend.py): MockAdapter and a scripted model, real auth, real job events.
test.use({ reducedMotion: "reduce" });

const FLAGSHIP = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges.";
let n = 0;

async function signUp(page: Page) {
  await page.goto("/register");
  await page.getByLabel("Name").fill("Ada");
  await page.getByLabel("Email").fill(`ada${Date.now()}${n++}@example.com`);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: /create account|register|sign up/i }).click();
  await expect(page.getByRole("heading", { level: 1, name: "What are we designing today?" })).toBeVisible();
}

async function askAndAnswer(page: Page) {
  await page.getByLabel("Describe a part or a change").fill(FLAGSHIP);
  await page.getByLabel("Describe a part or a change").press("Enter");
  await expect(page.getByRole("group", { name: "Question" })).toBeVisible();
  await page.getByRole("button", { name: "Plate corner" }).click();
  await page.getByLabel(/How far from the plate edges/).fill("10 mm");
  await page.getByRole("button", { name: "Answer" }).click();
  await expect(page.getByRole("region", { name: "Plan" })).toBeVisible();
}

test("flagship: offsets requested, answered, plan shown, approved, validation shown", async ({ page }) => {
  await signUp(page);
  await askAndAnswer(page);
  await expect(page).toHaveURL(/\/c\/conv_/);

  const plan = page.getByRole("region", { name: "Plan" });
  await expect(plan).toContainText("Plate length");
  await expect(plan).toContainText("120.00 mm");
  await expect(plan.getByText("You specified").first()).toBeVisible();
  await expect(plan.getByText("Assumed", { exact: true })).toHaveCount(0);
  await expect(page.getByTestId("announcer")).toHaveText("The plan is ready. Review it, then approve it to run.");

  await plan.getByRole("button", { name: "Approve and run" }).click();
  await expect(page.getByText("Approved", { exact: true })).toBeVisible(); // toast
  const validation = page.getByRole("region", { name: "Validation" });
  await expect(validation).toBeVisible();
  await expect(validation).toContainText("Geometric checks only. This does not certify the design.");
  await expect(plan.getByTestId("plan-decision")).toHaveText("Approved by you");
  await expect(page.getByRole("log").getByText("Completed and validated.")).toBeVisible();

  // the collapsed tool-step row expands to the operations that ran
  const row = page.getByRole("button", { name: /3 steps done/ });
  await expect(row).toHaveAttribute("aria-expanded", "false");
  await row.click();
  await page.locator(".steps").last().getByText("Show details").click();
  await expect(page.locator(".steps").getByText(/^create_sketch/).first()).toBeVisible();
  await expect(page.locator(".steps").getByText(/^add_hole/).first()).toBeVisible();

  // the conversation is in the sidebar and survives a reload
  await expect(page.getByRole("link", { name: /Create a mounting plate/ })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("region", { name: "Validation" })).toBeVisible();
  await expect(page.getByText(FLAGSHIP).first()).toBeVisible();
});

test("Approve is disabled while a parameter is assumed and enabled after the user confirms it", async ({ page }) => {
  await signUp(page);
  // the real plan is unchanged on the server (hash matches); only the view shown to the user carries an assumed value
  await page.route(/\/api\/v1\/projects\/[^/]+\/requests\/req_[^/]+$/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    if (body.approval) {
      for (const holder of [body.approval.plan, body.plan]) {
        const p = holder?.parameters.find((x: { id: string }) => x.id === "hole_edge_offset");
        if (p) Object.assign(p, { source: "default", confirmed: false });
      }
    }
    await route.fulfill({ response, json: body });
  });
  await askAndAnswer(page);
  const plan = page.getByRole("region", { name: "Plan" });
  const approve = plan.getByRole("button", { name: "Approve and run" });
  await expect(plan.getByText("Assumed", { exact: true })).toBeVisible();
  await expect(approve).toBeDisabled();
  await plan.getByRole("checkbox", { name: /Confirm hole offset from the edges/ }).check();
  await expect(approve).toBeEnabled();
  await approve.click();
  await expect(page.getByRole("region", { name: "Validation" })).toBeVisible();
});

test("a dropped event stream reconnects from the last sequence without duplicate messages", async ({ page }) => {
  await signUp(page);
  const urls: string[] = [];
  await page.routeWebSocket(/\/ws\/jobs\//, (ws) => {
    urls.push(ws.url());
    const server = ws.connectToServer();
    ws.onMessage((m) => server.send(m)); // the token message
    let seen = 0;
    server.onMessage((m) => {
      ws.send(m);
      // drop the first connection after a few events, before the clarification pause arrives
      if (urls.length === 1 && ++seen === 3) {
        ws.close();
        server.close();
      }
    });
  });
  await askAndAnswer(page);
  const plan = page.getByRole("region", { name: "Plan" });
  await plan.getByRole("button", { name: "Approve and run" }).click();
  await expect(page.getByRole("region", { name: "Validation" })).toBeVisible();

  expect(urls.length).toBeGreaterThanOrEqual(2);
  expect(new URL(urls[1]!).searchParams.get("after")).toBe("3");
  await expect(page.getByRole("region", { name: "Plan" })).toHaveCount(1);
  await expect(page.getByRole("region", { name: "Validation" })).toHaveCount(1);
  await expect(page.getByRole("group", { name: "Question" })).toHaveCount(1);
  await expect(page.getByRole("log").getByText("Completed and validated.")).toHaveCount(1);
});

test("the whole flow works with the keyboard alone", async ({ page }) => {
  await signUp(page);
  const tabTo = async (matches: (page: Page) => Promise<boolean>) => {
    for (let i = 0; i < 60; i++) {
      if (await matches(page)) return;
      await page.keyboard.press("Tab");
    }
    throw new Error("focus never reached the control");
  };
  const focused = (name: RegExp) => async (p: Page) =>
    p.evaluate((src) => {
      const el = document.activeElement as HTMLInputElement | null;
      if (!el) return false;
      const label = el.getAttribute("aria-label") ?? el.labels?.[0]?.textContent ?? el.textContent ?? "";
      return new RegExp(src).test(label);
    }, name.source);

  await tabTo(focused(/^Describe a part or a change$/));
  await page.keyboard.type(FLAGSHIP);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("group", { name: "Question" })).toBeVisible();

  await tabTo(focused(/^Plate corner$/));
  await page.keyboard.press("Space");
  await expect(page.getByRole("button", { name: "Plate corner" })).toHaveAttribute("aria-pressed", "true");
  await tabTo(focused(/How far from the plate edges/));
  await page.keyboard.type("10 mm");
  await tabTo(focused(/^Answer$/));
  await page.keyboard.press("Enter");

  await expect(page.getByRole("region", { name: "Plan" })).toBeVisible();
  await tabTo(focused(/^Approve and run$/));
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "Validation" })).toBeVisible();

  await expect(page.getByRole("complementary", { name: "Result panel" }).getByRole("tab", { name: "Preview" })).toBeFocused(); // the panel opens by itself and takes the focus
  await tabTo(focused(/^3 steps done/)); // from the start: the text of the whole page has these words too
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: /3 steps done/ })).toHaveAttribute("aria-expanded", "true");
  await tabTo(focused(/^Show details$/));
  await page.keyboard.press("Enter");
  await expect(page.locator(".steps").getByText(/^create_sketch/).first()).toBeVisible();
});

test("Send becomes Stop while a job runs and Stop cancels it", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  const posts: string[] = [];
  await mockConversations(page, [], (path) => {
    posts.push(path);
    if (path === "/requests") return { id: "req_run", conversation_id: "conv_run", job_id: "job_run", status: "received" };
    if (path.endsWith("/cancel")) return { id: "job_run", status: "cancelled" };
    return undefined;
  });
  await page.routeWebSocket(/\/ws\/jobs\/job_run/, (ws) => {
    const send = (sequence: number, type: string, payload = {}) => ws.send(JSON.stringify({ job_id: "job_run", sequence, type, timestamp: new Date().toISOString(), payload }));
    send(1, "queued");
    send(2, "started");
    ws.onMessage((m) => {
      if (String(m).includes("token")) return;
    });
    // `cancelled` is sent once the cancel request has been seen
    const wait = setInterval(() => {
      if (posts.some((p) => p.endsWith("/cancel"))) {
        clearInterval(wait);
        send(3, "cancelled", { reason: "cancelled_by_user" });
      }
    }, 50);
  });
  await page.goto("/");
  await page.getByLabel("Describe a part or a change").fill("Create a box");
  await page.getByLabel("Describe a part or a change").press("Enter");
  const stop = page.getByRole("button", { name: "Stop" });
  await expect(stop).toBeVisible();
  await stop.click();
  await expect(page.getByRole("log").getByText("Stopped. Nothing further was run.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible();
});

test("axe finds nothing on the finished conversation, light and dark", async ({ page }) => {
  await signUp(page);
  await askAndAnswer(page);
  await page.getByRole("region", { name: "Plan" }).getByRole("button", { name: "Approve and run" }).click();
  await expect(page.getByRole("region", { name: "Validation" })).toBeVisible();
  for (const theme of ["light", "dark"] as const) {
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(results.violations, `${theme}: ${results.violations.map((v) => v.id).join(", ")}`).toEqual([]);
  }
});
