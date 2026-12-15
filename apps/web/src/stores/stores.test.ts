import { beforeEach, describe, expect, it, vi } from "vitest";
import { useAuth } from "./auth";
import { useTheme } from "./theme";

function mockFetch(handler: (url: string, init: RequestInit) => { status: number; body?: unknown }) {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    const r = handler(url, init);
    return new Response(r.body === undefined ? null : JSON.stringify(r.body), { status: r.status, headers: { "Content-Type": "application/json" } });
  });
  return calls;
}

describe("theme store", () => {
  beforeEach(() => {
    useTheme.getState().forUser(null);
    delete document.documentElement.dataset.theme;
  });

  it("defaults to system and resolves it from the media query", () => {
    useTheme.getState().forUser(null);
    expect(useTheme.getState().mode).toBe("system");
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("stores the choice per user and restores it for that user only", () => {
    useTheme.getState().forUser("usr_a");
    useTheme.getState().setMode("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem("cadstudio.theme.usr_a")).toBe("dark");
    useTheme.getState().forUser("usr_b");
    useTheme.getState().setMode("light");
    useTheme.getState().forUser("usr_a");
    expect(useTheme.getState().mode).toBe("dark");
  });

  it("cycles light, dark, system", () => {
    useTheme.getState().setMode("light");
    useTheme.getState().cycle();
    expect(useTheme.getState().mode).toBe("dark");
    useTheme.getState().cycle();
    expect(useTheme.getState().mode).toBe("system");
    useTheme.getState().cycle();
    expect(useTheme.getState().mode).toBe("light");
  });

  it("ignores a garbage stored value", () => {
    localStorage.setItem("cadstudio.theme", "purple");
    useTheme.getState().forUser(null);
    expect(useTheme.getState().mode).toBe("system");
  });
});

describe("auth store", () => {
  beforeEach(() => {
    useAuth.setState({ status: "loading", profile: null, accessToken: null });
    vi.unstubAllGlobals();
  });

  const profile = { id: "usr_1", email: "a@b.co", display_name: "A", mode: "required", organizations: [] };
  const pair = { token_type: "bearer", access_token: "acc", refresh_token: "ref2", expires_in: 900, user_id: "usr_1" };

  it("signIn stores the refresh token, sends the access token and loads the profile", async () => {
    const calls = mockFetch((url) => (url.endsWith("/auth/login") ? { status: 200, body: pair } : { status: 200, body: profile }));
    await useAuth.getState().signIn("a@b.co", "pw");
    expect(useAuth.getState().status).toBe("signed_in");
    expect(localStorage.getItem("cadstudio.refresh")).toBe("ref2");
    const me = calls.find((c) => c.url.endsWith("/auth/me"))!;
    expect((me.init.headers as Record<string, string>).Authorization).toBe("Bearer acc");
  });

  it("bootstrap without a session ends signed out on a 401 envelope", async () => {
    mockFetch(() => ({ status: 401, body: { error: { code: "AUTHENTICATION_REQUIRED", message: "Sign in to continue.", retryable: false } } }));
    await useAuth.getState().bootstrap();
    expect(useAuth.getState().status).toBe("signed_out");
  });

  it("bootstrap works in local mode, where no token is needed", async () => {
    mockFetch(() => ({ status: 200, body: { ...profile, mode: "local" } }));
    await useAuth.getState().bootstrap();
    expect(useAuth.getState().status).toBe("signed_in");
  });

  it("a rejected refresh token is dropped and the user is signed out", async () => {
    localStorage.setItem("cadstudio.refresh", "stale");
    mockFetch(() => ({ status: 401, body: { error: { code: "AUTHENTICATION_REQUIRED", message: "Sign in to continue.", retryable: false } } }));
    await useAuth.getState().bootstrap();
    expect(useAuth.getState().status).toBe("signed_out");
    expect(localStorage.getItem("cadstudio.refresh")).toBeNull();
  });

  it("an expired access token is refreshed once and the call retried", async () => {
    mockFetch((url, init) => {
      if (url.endsWith("/auth/login")) return { status: 200, body: pair };
      if (url.endsWith("/auth/refresh")) return { status: 200, body: { ...pair, access_token: "acc2", refresh_token: "ref3" } };
      const auth = (init.headers as Record<string, string>).Authorization;
      return auth === "Bearer acc2" ? { status: 200, body: profile } : { status: 401, body: { error: { code: "AUTHENTICATION_REQUIRED", message: "x", retryable: false } } };
    });
    await useAuth.getState().signIn("a@b.co", "pw");
    expect(useAuth.getState().status).toBe("signed_in");
    expect(localStorage.getItem("cadstudio.refresh")).toBe("ref3");
  });

  it("signOut clears local state even when the server call fails", async () => {
    mockFetch(() => ({ status: 500 }));
    useAuth.setState({ status: "signed_in", profile, accessToken: "acc" } as never);
    localStorage.setItem("cadstudio.refresh", "r");
    await useAuth.getState().signOut();
    expect(useAuth.getState().status).toBe("signed_out");
    expect(localStorage.getItem("cadstudio.refresh")).toBeNull();
  });
});
