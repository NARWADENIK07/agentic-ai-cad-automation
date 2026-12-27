import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import type { Report } from "../../services/chat-api";
import type { Shown } from "../../stores/artifacts";
import { useAuth } from "../../stores/auth";
import { useChat } from "../../stores/chat";
import { HistoryTab } from "./Tabs";

const hoisted = vi.hoisted(() => ({ live: null as unknown, calls: [] as unknown[][], answer: null as unknown }));
vi.mock("../../services/chat-api", async (orig) => {
  const real = await orig<typeof import("../../services/chat-api")>();
  const row = (n: number) => ({ id: `rev_${n}`, number: n, kind: n === 1 ? "initial" : "promote", created_at: "2026-12-26T07:00:00Z", validation_status: "pass" });
  return {
    ...real,
    chatApi: {
      liveView: () => Promise.resolve(hoisted.live),
      revisions: () => Promise.resolve([row(1), row(2)]),
      showRevision: (...a: unknown[]) => { hoisted.calls.push(a); return hoisted.answer instanceof Error ? Promise.reject(hoisted.answer) : Promise.resolve(hoisted.answer); },
    },
  };
});

const shown = { projectId: "proj_1", requestId: "req_1", documentName: "plate", plan: null, artifacts: [], report: { revision: { revision_id: "rev_2" } } as unknown as Report } as Shown;
const show = () => render(<ToastProvider><HistoryTab shown={shown} /></ToastProvider>);

describe("Open in FreeCAD (D-077)", () => {
  beforeEach(() => {
    hoisted.calls = [];
    hoisted.answer = { document: "plate", number: 1, shown: "new_tab" };
    useChat.setState({ live: null });
    useAuth.setState({ profile: { id: "usr_a" } as never });
    localStorage.setItem("cadstudio.drawLive.usr_a", "on");
  });

  it("opens the version of its row and says so", async () => {
    hoisted.live = { enabled: true, available: true, reason: null };
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Open r0001 in FreeCAD" }));
    expect(hoisted.calls).toEqual([["proj_1", "plate", "rev_1"]]);
    expect(await screen.findByText("plate r0001 is open in FreeCAD")).toBeInTheDocument();
  });

  it("is absent when the live view is off for the server", async () => {
    hoisted.live = { enabled: false, available: false, reason: "off" };
    show();
    expect(await screen.findByText("r0001")).toBeInTheDocument();
    await waitFor(() => expect(useChat.getState().live).not.toBeNull());
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("is off with the reason while FreeCAD is closed", async () => {
    hoisted.live = { enabled: true, available: false, reason: "Start FreeCAD with the CAD Studio Live add-on." };
    show();
    const button = await screen.findByRole("button", { name: "Open r0002 in FreeCAD" });
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription("Start FreeCAD with the CAD Studio Live add-on.");
  });

  it("is off while the switch in the chat is off, and says so", async () => {
    localStorage.removeItem("cadstudio.drawLive.usr_a");
    hoisted.live = { enabled: true, available: true, reason: null };
    show();
    const button = await screen.findByRole("button", { name: "Open r0001 in FreeCAD" });
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription('To open a version in FreeCAD, turn on "Draw in my FreeCAD window" in the chat.');
  });

  it("shows the reason of a refusal", async () => {
    hoisted.live = { enabled: true, available: true, reason: null };
    hoisted.answer = new ApiError(422, "CAPABILITY_UNSUPPORTED", "Only parts made by the studio are opened there.");
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Open r0001 in FreeCAD" }));
    expect(await screen.findByText("Only parts made by the studio are opened there.")).toBeInTheDocument();
  });
});
