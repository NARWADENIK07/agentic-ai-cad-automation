import type { Page, Route } from "@playwright/test";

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

export const fontsReady = (page: Page) => page.evaluate(() => document.fonts.ready.then(() => true));
