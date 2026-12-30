import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { ToastProvider } from "../ui/Toast";
import { Composer } from "../../features/chat/Composer";
import { Home } from "../../features/home/Home";
import { ProjectNav, ProjectPage, ProjectsPage } from "../../features/workspace/Projects";
import { useChat } from "../../stores/chat";
import { useLayout } from "../../stores/layout";
import { useProjects } from "../../stores/projects";
import { Shell } from "./Shell";

// F59 session 1: where am I, which project is this, and does a button do what it says.
const h = vi.hoisted(() => ({ projects: [] as { id: string; name: string; role: string }[], created: 0 }));
vi.mock("../../services/admin-api", async (orig) => {
  const real = await orig<typeof import("../../services/admin-api")>();
  return { ...real, adminApi: {
    projects: () => Promise.resolve(h.projects),
    project: (id: string) => Promise.resolve({ description: "", created_at: "2026-12-30T10:00:00Z", ...h.projects.find((p) => p.id === id) }),
    documents: () => Promise.resolve([]),
    createProject: (name: string) => { h.created += 1; const row = { id: "proj_new", name, role: "owner" }; h.projects = [...h.projects, row]; return Promise.resolve(row); },
  } };
});
vi.mock("../../services/chat-api", async (orig) => ({
  ...(await orig<typeof import("../../services/chat-api")>()),
  chatApi: {
    projects: () => Promise.resolve(h.projects), liveView: () => Promise.reject(new Error("off")), list: () => Promise.resolve([]),
    createProject: () => { h.created += 1; return Promise.reject(new Error("a project must not be created")); },
  },
}));
vi.mock("../../services/intake-api", async (orig) => ({
  ...(await orig<typeof import("../../services/intake-api")>()),
  intakeApi: { list: () => Promise.resolve({ items: [], next_cursor: null, retention_days: null }) },
}));

const Where = () => { const l = useLocation(); return <output data-testid="where">{l.pathname + l.search}</output>; };
const show = (at: string) => render(
  <ToastProvider><MemoryRouter initialEntries={[at]}><Where /><Routes>
    <Route element={<Shell />}>
      <Route index element={<Home />} />
      <Route path="c/:id" element={<Composer />} />
      <Route path="dashboard" element={<p>Dashboard page</p>} />
      <Route path="projects" element={<ProjectsPage />} />
      <Route path="projects/:projectId" element={<ProjectPage />} />
      <Route path="projects/:projectId/jobs" element={<ProjectNav projectId="proj_1" role="owner" />} />
    </Route>
  </Routes></MemoryRouter></ToastProvider>,
);
const width = (px: number) => { Object.defineProperty(window, "innerWidth", { value: px, configurable: true, writable: true }); };
const main = () => screen.getByRole("navigation", { name: "Main" });

beforeEach(() => {
  width(1280);
  localStorage.clear();
  Object.assign(h, { projects: [{ id: "proj_1", name: "Plates", role: "owner" }, { id: "proj_2", name: "Brackets", role: "viewer" }], created: 0 });
  useLayout.setState({ sidebarOpen: true, panelOpen: false });
  useProjects.setState({ items: [], loaded: false, currentId: "proj_1" });
  useChat.getState().reset();
  useChat.setState({ projectId: "proj_1", recents: [{ conversationId: "conv_1", title: "Plate 120" }, { conversationId: "conv_2", title: "Disc" }] });
});

describe("project at the message box", () => {
  it.each(["/", "/c/conv_1"])("names the project new work goes to and links to it (%s)", async (at) => {
    show(at);
    const line = await screen.findByTestId("composer-project");
    expect(line).toHaveTextContent("Project: Plates");
    expect(within(line).getByRole("link", { name: "Plates" })).toHaveAttribute("href", "/projects/proj_1");
  });
  it("shows no line while the name is unknown, and finds the name of a project the chat has just made", async () => {
    h.projects = [];
    useChat.setState({ projectId: null });
    show("/");
    await waitFor(() => expect(useProjects.getState().loaded).toBe(true));
    expect(screen.queryByTestId("composer-project")).toBeNull();
    h.projects = [{ id: "proj_9", name: "My designs", role: "owner" }];
    useChat.setState({ projectId: "proj_9" });
    expect(await screen.findByTestId("composer-project")).toHaveTextContent("My designs");
  });
});

describe("where am I", () => {
  it("marks only the current page in the project links", async () => {
    show("/projects/proj_1/jobs");
    const nav = screen.getByRole("navigation", { name: "Project sections" });
    expect(within(nav).getByRole("link", { name: "Jobs" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getAllByRole("link").filter((l) => l.hasAttribute("aria-current"))).toHaveLength(1);
  });
  it("marks only the current page in the sidebar, and the working project in words", async () => {
    show("/dashboard");
    await within(main()).findByRole("link", { name: /Plates/ });
    const current = within(main()).getAllByRole("link").filter((l) => l.hasAttribute("aria-current"));
    expect(current.map((l) => l.textContent)).toEqual(["Dashboard"]);
    expect(within(main()).getByRole("link", { name: "Plates, current project" })).toBeInTheDocument();
    expect(within(main()).getByRole("link", { name: "Brackets" })).toBeInTheDocument();
  });
  it("marks the open chat and says whose chats are listed", async () => {
    show("/c/conv_2");
    expect(await screen.findByRole("heading", { name: "Recent chats in Plates" })).toBeInTheDocument();
    expect(within(main()).getByRole("link", { name: "Disc" })).toHaveAttribute("aria-current", "page");
    expect(within(main()).getByRole("link", { name: "Plate 120" })).not.toHaveAttribute("aria-current");
  });
});

describe("icon strip", () => {
  it("leads to the dashboard, the projects and the recent chats", async () => {
    width(1024);
    show("/");
    expect(await within(main()).findByRole("link", { name: "Dashboard" })).toHaveAttribute("href", "/dashboard");
    expect(within(main()).getByRole("link", { name: "All projects" })).toHaveAttribute("href", "/projects");
    await userEvent.click(within(main()).getByRole("button", { name: "Recent chats" }));
    await waitFor(() => expect(within(main()).getByRole("link", { name: "Plate 120" })).toHaveFocus());
  });
});

describe("drawer", () => {
  it("takes the focus, closes with Esc and gives the focus back", async () => {
    width(390);
    show("/");
    await userEvent.click(await screen.findByRole("button", { name: "Open sidebar" }));
    await waitFor(() => expect(screen.getByRole("link", { name: "New chat" })).toHaveFocus());
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.getByRole("button", { name: "Open sidebar" })).toHaveFocus());
  });
});

describe("Open a STEP file", () => {
  it("opens the real import of the current project, from the home page and from the attach menu", async () => {
    const first = show("/");
    await screen.findByTestId("composer-project");
    await userEvent.click(screen.getByRole("button", { name: "Open a STEP file" }));
    expect(await screen.findByRole("dialog", { name: "Import a document" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent(/^\/projects\/proj_1$/)); // a reload does not open it again
    first.unmount();
    show("/c/conv_1");
    await userEvent.click(screen.getByRole("button", { name: "Attach" }));
    await userEvent.click(screen.getByRole("menuitem", { name: /^STEP file/ }));
    expect(await screen.findByRole("dialog", { name: "Import a document" })).toBeInTheDocument();
    expect(h.created).toBe(0);
  });
  it("says why nothing opens when the role may not import", async () => {
    useChat.setState({ projectId: "proj_2" });
    show("/");
    await screen.findByTestId("composer-project");
    await userEvent.click(screen.getByRole("button", { name: "Open a STEP file" }));
    expect(await screen.findByText(/Your role in this project does not allow importing files/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("without a project creates none: it asks for one, and goes on to the import after the person made it", async () => {
    h.projects = [];
    useChat.setState({ projectId: null });
    useProjects.setState({ currentId: null });
    show("/");
    await userEvent.click(screen.getByRole("button", { name: "Open a STEP file" }));
    expect(await screen.findByText(/A STEP file is imported into a project/)).toBeInTheDocument();
    expect(h.created).toBe(0);
    await userEvent.click(screen.getByRole("button", { name: "New project" }));
    await userEvent.type(screen.getByLabelText("Project name"), "Plates");
    await userEvent.click(screen.getByRole("button", { name: "Create project" }));
    expect(await screen.findByRole("dialog", { name: "Import a document" })).toBeInTheDocument();
    expect(h.created).toBe(1);
  });
});

describe("panel button", () => {
  it("is there in the chat only, and an open panel comes back with the chat without taking the focus", async () => {
    show("/c/conv_1");
    await userEvent.click(screen.getByRole("button", { name: "Show preview" }));
    expect(screen.getByRole("complementary", { name: "Artifact panel" })).toBeInTheDocument();
    await userEvent.click(within(main()).getByRole("link", { name: "Dashboard" }));
    expect(screen.queryByRole("complementary")).toBeNull();
    expect(screen.queryByRole("button", { name: /preview/i })).toBeNull();
    const chat = within(main()).getByRole("link", { name: "Disc" });
    await userEvent.click(chat);
    expect(screen.getByRole("complementary", { name: "Artifact panel" })).toBeInTheDocument();
    expect(chat).toHaveFocus();
  });
});

it("serif text uses only weights that are loaded", () => {
  const loaded = [...readFileSync("src/main.tsx", "utf8").matchAll(/source-serif-4\/(\d+)\.css/g)].map((m) => m[1]);
  const weight = (file: string, rule: RegExp) => readFileSync(file, "utf8").match(rule)?.[1];
  expect(loaded).toContain(weight("src/styles/shell.css", /\.wordmark \{[^}]*font-weight: (\d+)/));
  expect(loaded).toContain(weight("src/features/workspace/workspace.css", /\.page__title \{ font: (\d+)/));
  expect(loaded).toContain(weight("src/components/ui/ui.css", /\.ui-dialog__title \{[^}]*font-weight: (\d+)/));
});
