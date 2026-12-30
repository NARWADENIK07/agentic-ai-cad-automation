import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { list, request, serve } from "../features/workspace/fake-server";
import { useChat } from "./chat";

// F59 session 3: the server hands requests out in pages, sorted by random ids. The chat needs all of them.
vi.mock("../services/job-stream", () => ({ followJob: () => ({ close: () => undefined }) }));
const P = "/projects/proj_1";
const requests = (q: URLSearchParams) => (q.get("cursor") === "next" ? list([request("b", "Second page", "conv_2")]) : list([request("a", "First page", "conv_1")], "next"));
const view = (id: string, text: string, conversation: string) => ({ ...request(id, text, conversation), awaiting: null, questions: [], approval: null, plan: null, report: null, error: null, job_id: null, job_status: "completed", artifacts: [] });

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("cadstudio.project", "proj_1");
  useChat.getState().reset();
  useChat.setState({ projectId: "proj_1", recents: [] });
});
afterEach(() => vi.unstubAllGlobals());

describe("conversations on a later page", () => {
  it("are in the recent chats", async () => {
    serve({ "/projects": list([{ id: "proj_1", name: "P" }]), [`${P}/requests`]: requests });
    await useChat.getState().refreshRecents();
    expect(useChat.getState().recents.map((r) => r.title).sort()).toEqual(["First page", "Second page"]);
  });
  it("open with their messages", async () => {
    serve({ "/projects": list([{ id: "proj_1", name: "P" }]), [`${P}/requests`]: requests, [`${P}/requests/req_b`]: view("b", "Second page", "conv_2") });
    await useChat.getState().open("conv_2");
    expect(useChat.getState().items[0]).toMatchObject({ kind: "user", text: "Second page" });
  });
  it("say so when nothing of them can be loaded, instead of an empty page", async () => {
    serve({ "/projects": list([{ id: "proj_1", name: "P" }]), [`${P}/requests`]: list([]) });
    await useChat.getState().open("conv_9");
    expect(useChat.getState().items).toEqual([expect.objectContaining({ kind: "assistant", text: expect.stringContaining("No message of this conversation could be loaded") })]);
  });
});
