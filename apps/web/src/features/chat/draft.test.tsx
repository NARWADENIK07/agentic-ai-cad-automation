import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "../../services/api";
import { useAuth } from "../../stores/auth";
import { useChat } from "../../stores/chat";
import { useProjects } from "../../stores/projects";
import { Composer } from "./Composer";

/* F59 session 2: text that was typed but not sent stays when the person leaves the page. */
const send = vi.fn(() => Promise.resolve());
beforeEach(async () => {
  vi.restoreAllMocks();
  send.mockClear();
  vi.spyOn(api, "logout").mockResolvedValue(undefined as never);
  await useAuth.getState().signOut();
  useAuth.setState({ profile: { id: "usr_a" } as never });
  useChat.getState().reset();
  useChat.setState({ send, refreshLive: () => Promise.resolve(), projectId: null } as never);
  useProjects.setState({ importPath: () => Promise.resolve("/import") } as never);
});
const app = (at = "/") => render(
  <MemoryRouter initialEntries={[at]}>
    <Link to="/">back</Link><Link to="/c/one">one</Link><Link to="/c/two">two</Link>
    <Routes><Route path="/" element={<Composer />} /><Route path="/c/:conversationId" element={<Composer />} /><Route path="/import" element={<p>Import</p>} /></Routes>
  </MemoryRouter>);
const box = () => screen.getByLabelText<HTMLTextAreaElement>("Describe a part or a change");
const go = (name: string) => userEvent.click(screen.getByRole("link", { name }));

it("puts the text back after choosing STEP in the attach menu", async () => {
  app();
  await userEvent.type(box(), "a plate with 4 holes");
  await userEvent.click(screen.getByRole("button", { name: "Attach" }));
  await userEvent.click(screen.getByRole("menuitem", { name: /^STEP file/ }));
  expect(await screen.findByText("Import")).toBeVisible();
  await go("back");
  expect(box()).toHaveValue("a plate with 4 holes");
});
it("keeps the text of each conversation apart", async () => {
  app("/c/one");
  await userEvent.type(box(), "make it longer");
  await go("two");
  expect(box()).toHaveValue("");
  await go("one");
  expect(box()).toHaveValue("make it longer");
});
it("is gone after Send", async () => {
  app();
  await userEvent.type(box(), "a box{Enter}");
  expect(send).toHaveBeenCalledWith("a box");
  await go("one");
  await go("back");
  expect(box()).toHaveValue("");
});
it("is gone after sign-out, and another person never sees it", async () => {
  const first = app();
  await userEvent.type(box(), "secret part");
  first.unmount();
  useAuth.setState({ profile: { id: "usr_b" } as never });
  const other = app();
  expect(box()).toHaveValue("");
  other.unmount();
  await useAuth.getState().signOut();
  useAuth.setState({ profile: { id: "usr_a" } as never });
  app();
  await waitFor(() => expect(box()).toHaveValue(""));
});
it("a suggestion of the home page replaces the text", () => {
  render(<MemoryRouter><Composer initial="Create a mounting plate" /></MemoryRouter>);
  expect(box()).toHaveValue("Create a mounting plate");
});
