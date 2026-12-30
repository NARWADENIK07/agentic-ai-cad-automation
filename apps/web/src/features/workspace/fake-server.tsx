import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";

// Only for tests: a server at the network level, so a test does not know which function of the app asks.
type Answer = unknown | ((query: URLSearchParams) => unknown);
export const fail = (status: number, code: string, message = code) => ({ fail: { status, body: { error: { code, message, correlation_id: "cor_1", retryable: false } } } });
export const list = (items: unknown[], next_cursor: string | null = null) => ({ items, next_cursor });

/** Serves `routes` (path below `/api/v1` -> answer) and returns every address that was asked, in order. Unknown paths answer 404. */
export function serve(routes: Record<string, Answer>): string[] {
  const asked: string[] = [];
  vi.stubGlobal("fetch", async (input: string) => {
    const url = new URL(String(input), "http://localhost");
    const path = url.pathname.replace("/api/v1", "");
    asked.push(path + url.search);
    const answer = routes[path];
    const value = await (typeof answer === "function" ? (answer as (q: URLSearchParams) => unknown)(url.searchParams) : answer);
    const bad = (value === undefined ? fail(404, "NOT_FOUND", "Not found.") : value) as { fail?: { status: number; body: unknown } };
    if (bad?.fail) return new Response(JSON.stringify(bad.fail.body), { status: bad.fail.status, headers: { "Content-Type": "application/json" } });
    return new Response(JSON.stringify(value), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  return asked;
}

export function show(at: string, path: string, page: ReactElement) {
  return render(<ToastProvider><MemoryRouter initialEntries={[at]}><Routes><Route path={path} element={page} /></Routes></MemoryRouter></ToastProvider>);
}

export const WHEN = "2026-12-10T09:31:00+00:00";
export const ADA = `usr_${"a".repeat(32)}`;
export const VIC = `usr_${"b".repeat(32)}`;
export const STRANGER = `usr_2c9d4e1f${"0".repeat(24)}`;
export const member = (user_id: string, display_name: string, email: string) => ({ user_id, display_name, email, role: "engineer", joined_at: WHEN });
export const ORG = { id: "org_1", name: "Org", role: "owner", roles: [], members: [member(ADA, "Ada", "ada@example.com"), member(VIC, "Vic", "vic@example.com")] };
export const PROJECT = { id: "proj_1", name: "Plates", description: "", created_at: WHEN, role: "owner", organization_id: "org_1" };
export const job = (id: string, extra: object = {}) => ({
  id, request_id: `req_${id}`, kind: "agent_request", status: "completed", cancel_requested: false, result: null, error: null, created_at: WHEN, updated_at: WHEN, started_at: WHEN, finished_at: "2026-12-10T09:31:04+00:00", ...extra,
});
export const request = (id: string, text: string, conversation_id = "conv_1", title = text) => ({ id: `req_${id}`, conversation_id, title, text, created_at: WHEN });
