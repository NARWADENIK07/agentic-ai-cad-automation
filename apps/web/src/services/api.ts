/** Small typed client over `/api/v1`. Types come from `api-schema.ts` (generated from docs/openapi.json). */
import type { components } from "./api-schema";

export type Credentials = components["schemas"]["Credentials"];
export type Registration = components["schemas"]["Registration"];

export interface TokenPair {
  token_type: "bearer";
  access_token: string;
  refresh_token: string;
  expires_in: number; // seconds
  user_id: string;
}

export interface Profile {
  id: string;
  email: string;
  display_name: string;
  mode: "required" | "local";
  organizations: { id: string; role: string }[];
}

/** C11 error body: `{"error": {code, message, correlation_id, retryable}}`. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly retryable = false,
    readonly correlationId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const BASE = "/api/v1";

type TokenSource = { access: () => string | null; refresh: () => Promise<string | null> };
let tokens: TokenSource = { access: () => null, refresh: async () => null };

/** The auth store plugs itself in here, so this module never imports it. */
export function setTokenSource(source: TokenSource): void {
  tokens = source;
}

async function toError(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as { error?: { code?: string; message?: string; retryable?: boolean; correlation_id?: string } };
    const e = body.error;
    if (e) return new ApiError(res.status, e.code ?? "INTERNAL_ERROR", e.message ?? "The request failed.", e.retryable ?? false, e.correlation_id);
  } catch {
    /* not JSON */
  }
  return new ApiError(res.status, res.status >= 500 ? "INTERNAL_ERROR" : "INVALID_PARAMETERS", `The server answered ${res.status}. Retry in a moment.`, res.status >= 500);
}

export async function request<T>(
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  options: { body?: unknown; auth?: boolean; idempotencyKey?: string } = {},
): Promise<T> {
  const { body, auth = true, idempotencyKey } = options;
  const send = (token: string | null) => {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (token) headers.Authorization = `Bearer ${token}`;
    if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
    return fetch(`${BASE}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  };
  let res: Response;
  try {
    res = await send(auth ? tokens.access() : null);
    if (res.status === 401 && auth) {
      const fresh = await tokens.refresh();
      if (fresh) res = await send(fresh);
    }
  } catch {
    throw new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond. Check that the server is running, then retry.", true);
  }
  if (!res.ok) throw await toError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Every row of a list the server hands out in pages. Stops when a page repeats its cursor, so a wrong answer cannot loop for ever. */
export async function requestAll<T>(path: string): Promise<T[]> {
  const rows: T[] = [];
  const seen = new Set<string>();
  for (let cursor: string | null = null; ; ) {
    const page: { items: T[]; next_cursor?: string | null } = await request("GET", `${path}?limit=200${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`);
    rows.push(...page.items);
    cursor = page.next_cursor ?? null;
    if (!cursor || seen.has(cursor)) return rows;
    seen.add(cursor);
  }
}

/**
 * An authenticated GET of a binary body (artifact download, preview mesh). `url` is the `/api/v1/...` address
 * the API itself put in an artifact view. Returns the bytes and the response headers.
 */
export async function requestBytes(url: string): Promise<{ bytes: ArrayBuffer; headers: Headers }> {
  if (!url.startsWith(`${BASE}/`)) throw new ApiError(0, "INVALID_PARAMETERS", "That address is not an API address.");
  const send = (token: string | null) => fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  let res: Response;
  try {
    res = await send(tokens.access());
    if (res.status === 401) {
      const fresh = await tokens.refresh();
      if (fresh) res = await send(fresh);
    }
  } catch {
    throw new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond. Check that the server is running, then retry.", true);
  }
  if (!res.ok) throw await toError(res);
  return { bytes: await res.arrayBuffer(), headers: res.headers };
}

/** An authenticated request whose answer is text (a workflow export or a macro). Returns the text and the response headers. */
export async function requestText(method: "GET" | "POST", path: string, body?: unknown): Promise<{ text: string; headers: Headers }> {
  const send = (token: string | null) =>
    fetch(`${BASE}${path}`, {
      method,
      headers: { ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  let res: Response;
  try {
    res = await send(tokens.access());
    if (res.status === 401) {
      const fresh = await tokens.refresh();
      if (fresh) res = await send(fresh);
    }
  } catch {
    throw new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond. Check that the server is running, then retry.", true);
  }
  if (!res.ok) throw await toError(res);
  return { text: await res.text(), headers: res.headers };
}

export const api = {
  login: (body: Credentials) => request<TokenPair>("POST", "/auth/login", { body, auth: false }),
  register: (body: Registration) => request<{ user_id: string; organization_id: string; email: string }>("POST", "/auth/register", { body, auth: false }),
  refresh: (refresh_token: string) => request<TokenPair>("POST", "/auth/refresh", { body: { refresh_token }, auth: false }),
  logout: () => request<void>("POST", "/auth/logout"),
  me: () => request<Profile>("GET", "/auth/me"),
};

/** Raw-body POST for a document import (`Content-Type: application/octet-stream`). */
export async function requestUpload<T>(path: string, file: Blob, idempotencyKey?: string): Promise<T> {
  const send = (token: string | null) =>
    fetch(`${BASE}${path}`, { method: "POST", headers: { "Content-Type": "application/octet-stream", ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: file });
  let res: Response;
  try {
    res = await send(tokens.access());
    if (res.status === 401) {
      const fresh = await tokens.refresh();
      if (fresh) res = await send(fresh);
    }
  } catch {
    throw new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond. Check that the server is running, then retry.", true);
  }
  if (!res.ok) throw await toError(res);
  return (await res.json()) as T;
}
