import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "../app/App"; // the whole app, as in the browser: what it connects is part of the test
import { useProjects } from "./projects";
import { useArtifacts } from "./artifacts";
import { useAttachment } from "./attachment";
import { useAuth } from "./auth";
import { useChat } from "./chat";
import { useLayout } from "./layout";
import { fail, list, request, serve } from "../features/workspace/fake-server";

// F59-NEXT-PERSON: one person signs out, another signs in on the same page, without a reload.
// The tests cover the stores named here and answers that arrive late. They do not say that nothing else is left in the browser.
vi.mock("../services/job-stream", () => ({ followJob: () => ({ close: () => undefined }) }));
const SECRET = "Plate for customer X";
const profile = (id: string) => ({ id, email: `${id}@example.com`, display_name: id, mode: "required" as const, organizations: [] });
const PAIR = { token_type: "bearer", access_token: "b", refresh_token: "rb", expires_in: 900, user_id: "usr_b" };
const BOB = { "/auth/logout": {}, "/auth/login": PAIR, "/auth/me": profile("usr_b"), "/projects": list([]) };
const tick = () => new Promise((r) => setTimeout(r, 20));
/** Everything these stores hold, as text. */
const held = () => JSON.stringify([useChat.getState(), useProjects.getState(), useArtifacts.getState(), useAttachment.getState()]);
const signInBob = () => useAuth.getState().signIn("usr_b@example.com", "correct horse battery");

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("cadstudio.refresh", "ra");
  localStorage.setItem("cadstudio.project", "proj_a");
  useAuth.setState({ status: "signed_in", profile: profile("usr_a"), accessToken: "a" });
  useChat.setState({ ...useChat.getInitialState(), projectId: "proj_a", conversationId: "conv_a", recents: [{ conversationId: "conv_a", title: SECRET }], recentsState: "ready", items: [{ id: "u", kind: "user", text: SECRET }] as never });
  useProjects.setState({ items: [{ id: "proj_a", name: SECRET, description: "", created_at: "", role: "owner" }], loaded: true, currentId: "proj_a" });
  useArtifacts.setState({ shown: { projectId: "proj_a", requestId: "req_a", documentName: SECRET } as never, openedFor: ["req_a"], tab: "history" });
  useLayout.setState({ panelOpen: true });
  useAttachment.setState({ file: { name: `${SECRET}.pdf`, state: "ready", projectId: "proj_a", drawingId: "d", jobId: null, values: 1, problem: null } });
});
afterEach(() => vi.unstubAllGlobals());

describe("the next person", () => {
  it("finds nothing of the first one in the chats, projects, preview and attachment after a sign-out", async () => {
    serve(BOB);
    await useAuth.getState().signOut();
    expect(held()).not.toContain(SECRET);
    expect(useArtifacts.getState()).toMatchObject({ shown: null, openedFor: [], tab: "preview" });
    expect(useLayout.getState().panelOpen).toBe(false);
    expect(localStorage.getItem("cadstudio.project")).toBeNull();
    await signInBob();
    await useChat.getState().refreshRecents();
    await useProjects.getState().load();
    expect(held()).not.toContain(SECRET);
    expect(useChat.getState()).toMatchObject({ projectId: null, recents: [], recentsState: "ready" });
  });
  it("finds nothing after a session that ended by itself", async () => {
    serve({ ...BOB, "/projects": fail(401, "AUTHENTICATION_REQUIRED"), "/auth/refresh": fail(401, "AUTHENTICATION_REQUIRED") });
    void useProjects.getState().load();
    await vi.waitFor(() => expect(useAuth.getState().status).toBe("signed_out"));
    expect(held()).not.toContain(SECRET);
  });
  it("finds nothing of a message that ended the session because it was refused", async () => {
    serve({ ...BOB, "/projects/proj_a/requests": fail(401, "AUTHENTICATION_REQUIRED"), "/auth/refresh": fail(401, "AUTHENTICATION_REQUIRED") });
    void useChat.getState().send(SECRET);
    await vi.waitFor(() => expect(useAuth.getState().status).toBe("signed_out"));
    await tick();
    expect(held()).not.toContain(SECRET);
    expect(useChat.getState().items).toEqual([]);
  });
  it("does not get a late list of chats of the first one, and can look up the own project", async () => {
    let late = (_: unknown) => {};
    serve({ ...BOB, "/projects/proj_a/requests": () => new Promise((r) => { late = r; }) });
    void useChat.getState().refreshRecents();
    await tick();
    await useAuth.getState().signOut();
    await signInBob();
    late(list([request("a", SECRET)]));
    await tick();
    expect(held()).not.toContain(SECRET);
    await useChat.getState().refreshRecents();
    expect(useChat.getState().recentsState).toBe("ready");
  });
  it("does not get a list whose answer had begun before the sign-out", async () => {
    let late = (_: unknown) => {};
    serve(BOB);
    const answered = fetch;
    vi.stubGlobal("fetch", (url: string) => (url.includes("/requests") ? Promise.resolve({ ok: true, status: 200, json: () => new Promise((r) => { late = r; }) }) : answered(url)));
    void useChat.getState().refreshRecents();
    await tick();
    await useAuth.getState().signOut();
    await signInBob();
    useChat.setState({ projectId: "proj_a" }); // even if the next person works in the same project
    late(list([request("a", SECRET)]));
    await tick();
    expect(held()).not.toContain(SECRET);
  });
  it("does not get the late project of the first one, also when it was being looked up at the sign-out", async () => {
    const answers: ((v: unknown) => void)[] = [];
    useChat.setState({ projectId: null });
    serve({ ...BOB, "/projects": () => (answers.length ? list([]) : new Promise((r) => answers.push(r))) });
    void useChat.getState().refreshRecents();
    await tick();
    await useAuth.getState().signOut();
    await signInBob();
    await Promise.race([useChat.getState().refreshRecents(), tick()]);
    answers[0]!(list([{ id: "proj_a", name: SECRET }]));
    await tick();
    expect(useChat.getState()).toMatchObject({ projectId: null, recentsState: "ready" });
  });
  it("does not get the text of a message whose sending fails late", async () => {
    let late = (_: unknown) => {};
    serve({ ...BOB, "/projects/proj_a/requests": () => new Promise((r) => { late = r; }) });
    void useChat.getState().send(SECRET);
    await tick();
    await useAuth.getState().signOut();
    await signInBob();
    late(fail(500, "INTERNAL_ERROR"));
    await tick();
    expect(held()).not.toContain(SECRET);
  });
  it("never has a request of the first one repeated with the own sign-in", async () => {
    let late = (_: unknown) => {};
    const asked = serve({ ...BOB, "/auth/refresh": PAIR, "/projects/proj_a/requests": () => new Promise((r) => { late = r; }) });
    void useChat.getState().send(SECRET);
    await tick();
    await useAuth.getState().signOut();
    await signInBob();
    const before = asked.length;
    late(fail(401, "AUTHENTICATION_REQUIRED"));
    await tick();
    expect(asked.slice(before)).toEqual([]);
  });
  it.each(["fails", "succeeds"])("stays signed in when a renewal of the first one %s late", async (how) => {
    let late = (_: unknown) => {};
    serve({ ...BOB, "/projects": fail(401, "AUTHENTICATION_REQUIRED"), "/auth/refresh": () => new Promise((r) => { late = r; }) });
    void useProjects.getState().load();
    await tick();
    await useAuth.getState().signOut();
    await signInBob();
    late(how === "fails" ? fail(401, "AUTHENTICATION_REQUIRED") : { ...PAIR, access_token: "a2", refresh_token: "ra2" });
    await tick();
    expect(useAuth.getState()).toMatchObject({ status: "signed_in", accessToken: "b" });
    expect(localStorage.getItem("cadstudio.refresh")).toBe("rb");
  });
  it("can renew the own session after the one before ended by itself", async () => {
    let renewals = 0;
    serve({ ...BOB, "/projects": fail(401, "AUTHENTICATION_REQUIRED"), "/auth/refresh": () => (renewals++ ? { ...PAIR, access_token: "b2" } : fail(401, "AUTHENTICATION_REQUIRED")) });
    void useProjects.getState().load();
    await vi.waitFor(() => expect(useAuth.getState().status).toBe("signed_out"));
    await signInBob();
    await useProjects.getState().load();
    expect([renewals, useAuth.getState().accessToken]).toEqual([2, "b2"]);
  });
});
