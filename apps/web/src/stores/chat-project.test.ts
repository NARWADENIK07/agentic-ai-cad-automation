import { beforeEach, describe, expect, it, vi } from "vitest";
import { useChat } from "./chat";

// F59 session 1: looking at the app never creates a project; sending the first message does.
const h = vi.hoisted(() => ({ projects: [] as { id: string; name: string }[], created: [] as string[], sentTo: [] as string[], lookups: 0, answer: null as null | Promise<void> }));
vi.mock("../services/job-stream", () => ({ followJob: () => ({ close: () => undefined }) }));
vi.mock("../services/chat-api", async (orig) => ({
  ...(await orig<typeof import("../services/chat-api")>()),
  chatApi: {
    diagnostics: () => Promise.resolve({ model: null, adapters: ["mock"], default_adapter: "mock" }),
    projects: async () => { h.lookups += 1; const found = [...h.projects]; await h.answer; return found; },
    createProject: (name: string) => { h.created.push(name); const p = { id: "proj_new", name }; h.projects.push(p); return Promise.resolve(p); },
    list: () => Promise.resolve([]),
    create: (project: string) => { h.sentTo.push(project); return Promise.resolve({ id: "req_1", conversation_id: "conv_1", job_id: "job_1" }); },
  },
}));

beforeEach(() => {
  localStorage.clear();
  Object.assign(h, { projects: [], created: [], sentTo: [], lookups: 0, answer: null });
  useChat.getState().reset();
  useChat.setState({ projectId: null, recents: [], run: "idle" });
});

describe("a user without a project", () => {
  it("opening the app creates none", async () => {
    await useChat.getState().init();
    expect(h.lookups).toBe(1); // it did look
    expect(h.created).toEqual([]);
    expect(useChat.getState()).toMatchObject({ projectId: null, recents: [], adapter: "mock" });
    expect(localStorage.getItem("cadstudio.project")).toBeNull();
  });
  it("the first message creates \"My designs\" and goes there", async () => {
    await useChat.getState().init();
    await useChat.getState().send("Create a mounting plate");
    expect(h.created).toEqual(["My designs"]);
    expect(h.sentTo).toEqual(["proj_new"]);
    expect(localStorage.getItem("cadstudio.project")).toBe("proj_new");
  });
  it("a message sent while the app still looks, and two callers at once, create only one", async () => {
    let go = () => {};
    h.answer = new Promise<void>((r) => { go = r; });
    const opening = useChat.getState().init();
    const sending = useChat.getState().send("Create a mounting plate");
    const attaching = useChat.getState().project();
    go();
    await Promise.all([opening, sending, attaching]);
    expect(h.created).toEqual(["My designs"]);
    expect(await attaching).toBe("proj_new");
  });
});

it("a user with a project: opening and sending use it, nothing is created", async () => {
  h.projects = [{ id: "proj_1", name: "Plates" }, { id: "proj_2", name: "Brackets" }];
  localStorage.setItem("cadstudio.project", "proj_2");
  await useChat.getState().init();
  expect(useChat.getState().projectId).toBe("proj_2");
  await useChat.getState().send("Create a mounting plate");
  expect(h.sentTo).toEqual(["proj_2"]);
  expect(h.created).toEqual([]);
});
