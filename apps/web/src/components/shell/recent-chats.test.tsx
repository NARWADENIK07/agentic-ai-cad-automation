import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useChat } from "../../stores/chat";
import { useProjects } from "../../stores/projects";
import { fail, list, request, serve } from "../../features/workspace/fake-server";
import { Sidebar } from "./Sidebar";

// F59 session 5: "No conversations yet." only after the server has said so, for the project that is named above it.
const EMPTY = "No conversations yet.";
const PROJECTS = { "/projects": list([{ id: "proj_1", name: "Plates", role: "owner" }, { id: "proj_2", name: "Brackets", role: "owner" }]) };
const open = (routes: Record<string, unknown>) => {
  serve({ ...PROJECTS, ...routes });
  render(<MemoryRouter initialEntries={["/settings"]}><Sidebar rail={false} onToggle={() => {}} onNavigate={() => {}} /></MemoryRouter>);
};
beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("cadstudio.project", "proj_1");
  useChat.setState({ ...useChat.getInitialState(), projectId: null, recents: [] }, true);
  useProjects.setState({ items: [], loaded: false, currentId: "proj_1" });
});
afterEach(() => vi.unstubAllGlobals());

describe("recent chats on a page that is not the chat", () => {
  it("are listed", async () => {
    open({ "/projects/proj_1/requests": list([request("a", "Plate 120")]) });
    expect(await screen.findByRole("link", { name: "Plate 120" })).toBeVisible();
    expect(screen.queryByText(EMPTY)).not.toBeInTheDocument();
  });
  it("while they are loading, the sidebar does not say that there are none", async () => {
    open({ "/projects/proj_1/requests": () => new Promise(() => undefined) });
    await screen.findByRole("heading", { name: "Recent chats in Plates" });
    expect(screen.queryByText(EMPTY)).not.toBeInTheDocument();
    expect(screen.getByText("Loading chats")).toBeVisible();
  });
  it("when they cannot be read, it says that", async () => {
    open({ "/projects/proj_1/requests": fail(500, "INTERNAL_ERROR") });
    expect(await screen.findByText("The chats could not be loaded.")).toBeVisible();
    expect(screen.queryByText(EMPTY)).not.toBeInTheDocument();
  });
  it("a project without chats says so", async () => {
    open({ "/projects/proj_1/requests": list([]) });
    expect(await screen.findByText(EMPTY)).toBeVisible();
  });
  it("after a change of the project, the chats of the old one are gone at once, and a late answer does not bring them back", async () => {
    let late = (_: unknown) => {};
    open({ "/projects/proj_1/requests": () => new Promise((r) => { late = r; }), "/projects/proj_2/requests": list([request("b", "Bracket 40")]) });
    await screen.findByRole("heading", { name: "Recent chats in Plates" });
    await vi.waitFor(() => expect(useProjects.getState().loaded).toBe(true));
    useProjects.getState().select("proj_2");
    expect(await screen.findByRole("link", { name: "Bracket 40" })).toBeVisible();
    late(list([request("a", "Plate 120")]));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole("link", { name: "Plate 120" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Bracket 40" })).toBeVisible();
  });
});
