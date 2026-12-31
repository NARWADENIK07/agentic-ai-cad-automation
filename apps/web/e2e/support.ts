import { expect, type Page, type Route } from "@playwright/test";

export const USER = { id: "usr_test", email: "ada@example.com", display_name: "Ada", mode: "required", organizations: [{ id: "org_test", role: "owner" }] };
const PAIR = { token_type: "bearer", access_token: "access-1", refresh_token: "refresh-2", expires_in: 900, user_id: USER.id };

const json = (route: Route, status: number, body: unknown) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
export const apiError = (code: string, message: string) => ({ error: { code, message, correlation_id: "cor_test", retryable: false } });

/** Mock /api/v1 in the browser so the smoke tests need no backend. `signedIn` seeds a refresh token. */
export async function mockApi(page: Page, opts: { signedIn?: boolean; theme?: "light" | "dark" | "system"; loginError?: boolean } = {}) {
  await page.addInitScript(
    ([signedIn, theme]) => {
      if (signedIn) localStorage.setItem("cadstudio.refresh", "refresh-1");
      if (theme) localStorage.setItem("cadstudio.theme", theme);
    },
    [opts.signedIn ?? false, opts.theme ?? null] as const,
  );
  await mockChatBasics(page);
  await page.route("**/api/v1/auth/**", async (route) => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1/auth", "");
    if (path === "/me") {
      const ok = route.request().headers().authorization === "Bearer access-1";
      return ok ? json(route, 200, USER) : json(route, 401, apiError("AUTHENTICATION_REQUIRED", "Sign in to continue."));
    }
    if (path === "/refresh") return json(route, 200, PAIR);
    if (path === "/login") {
      return opts.loginError ? json(route, 401, apiError("AUTHENTICATION_REQUIRED", "Email or password is not correct. Check both, then try again.")) : json(route, 200, PAIR);
    }
    if (path === "/logout") return route.fulfill({ status: 204 });
    return json(route, 404, apiError("NOT_FOUND", "Not found."));
  });
}

const DIAG = { status: "ok", adapters: ["mock"], default_adapter: "mock", model: { id: "test-model", is_local: true } };

/** Chat endpoints with nothing in them, so shell tests never reach for a backend. */
export async function mockChatBasics(page: Page) {
  await page.route("**/api/v1/diagnostics", (route) => json(route, 200, DIAG));
  await page.route("**/api/v1/adapters", (route) => json(route, 200, { items: [{ id: "mock", default: true, known: true }], next_cursor: null }));
  await page.route("**/api/v1/projects**", (route) => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    if (path === "/projects" && route.request().method() === "POST") return json(route, 201, { id: "proj_1", name: "My designs" });
    if (path === "/projects") return json(route, 200, { items: [{ id: "proj_1", name: "My designs" }], next_cursor: null });
    if (path.endsWith("/requests")) return json(route, 200, { items: [], next_cursor: null });
    return json(route, 404, apiError("NOT_FOUND", "Not found."));
  });
}

export interface MockRequest {
  id: string;
  conversation_id: string;
  text: string;
  created_at: string;
  view: Record<string, unknown>;
}

/** Serve conversations from fixtures: list, view and (empty) events. POSTs are answered by `onPost`, or refused. */
export async function mockConversations(page: Page, requests: MockRequest[], onPost?: (path: string, body: unknown) => unknown) {
  await page.route("**/api/v1/projects/proj_1/**", (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.replace("/api/v1/projects/proj_1", "");
    if (req.method() === "POST") {
      const answer = onPost?.(path, req.postDataJSON());
      return answer === undefined ? json(route, 404, apiError("NOT_FOUND", "Not found.")) : json(route, 202, answer);
    }
    if (path === "/requests") {
      return json(route, 200, { items: requests.map(({ view: _v, ...r }) => ({ ...r, title: r.text.slice(0, 80) })), next_cursor: null });
    }
    const one = /^\/requests\/([^/]+)$/.exec(path);
    const hit = one && requests.find((r) => r.id === one[1]);
    if (hit) return json(route, 200, { id: hit.id, conversation_id: hit.conversation_id, text: hit.text, status: "x", awaiting: null, questions: [], approval: null, plan: null, report: null, error: null, job_id: `job_${hit.id}`, job_status: "completed", ...hit.view });
    if (/\/jobs\/[^/]+\/events$/.test(path)) return json(route, 200, { items: [], next_cursor: null });
    return json(route, 404, apiError("NOT_FOUND", "Not found."));
  });
}

export const fontsReady = (page: Page) => page.evaluate(() => document.fonts.ready.then(() => true));

/** The page really is the sign-in page, before a picture of it is taken. A signed-in person sees the form for a moment too, so it waits first. */
export async function expectSignInPage(page: Page) {
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
  await expect(page.getByLabel("Password")).toBeVisible();
  await expect(page).toHaveURL(/\/login$/);
}
