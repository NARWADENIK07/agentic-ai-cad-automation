import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import type { JobEvent } from "../../services/chat-api";
import { useChat } from "../../stores/chat";
import { ErrorCard } from "../chat/ErrorCard";
import { JobProgress } from "../drawings/JobProgress";
import { WAITING, measuringText, onEvent } from "../drawings/wizard-model";
import { JobPage } from "./Jobs";

/** D-088, 9a: the text when FreeCAD was stopped but could not be closed, in the chat, the drawing wizard and the job page. */
const CANCEL = "Stopped, but FreeCAD could not be closed and may still be running in the background. Nothing it still does will be used.";
const TIMEOUT = "FreeCAD did not finish in time and could not be closed. It may still be running in the background. Nothing it still does will be used.";
const error = { code: "EXECUTION_TIMEOUT", message: TIMEOUT, retryable: true };
const left = { process_left: true, process_id: 4711 };
const ev = (sequence: number, type: string, payload: Record<string, unknown> = {}) => ({ job_id: "job_1", sequence, type, timestamp: "2026-12-28T12:00:00Z", payload }) as JobEvent;
const cancelled = ev(2, "cancelled", { reason: "cancelled_by_user", message: CANCEL, ...left });
const failed = ev(2, "failed", { error, ...left });

const h = vi.hoisted(() => ({ onEvent: null as null | ((e: unknown) => void), job: {} as Record<string, unknown>, events: [] as unknown[] }));
vi.mock("../../services/job-stream", () => ({ followJob: (o: { onEvent: (e: unknown) => void }) => { h.onEvent = o.onEvent; return { close: () => {} }; } }));
vi.mock("../../services/admin-api", () => ({ adminApi: { job: async () => h.job, jobEvents: async () => h.events, cancelJob: vi.fn(), project: async () => ({ id: "p", name: "P", role: "owner" }), projects: async () => [] } }));
vi.mock("../../services/chat-api", async (original) => ({
  ...(await original<object>()),
  chatApi: { create: async () => ({ id: "req_1", conversation_id: "c", job_id: "job_1", status: "queued" }), get: async () => { throw new Error("no view"); }, projects: async () => [{ id: "p", name: "P" }], recents: async () => [], conversations: async () => [] },
}));

describe("the chat", () => {
  beforeEach(() => useChat.setState({ projectId: "p", items: [], lastSequence: 0, run: "idle" }));
  const run = async (e: JobEvent) => {
    await useChat.getState().send("Create a plate");
    h.onEvent!(ev(1, "queued"));
    h.onEvent!(e);
    await vi.waitFor(() => expect(useChat.getState().lastSequence).toBe(2));
    await vi.waitFor(() => expect(useChat.getState().run).toBe("idle"));
    return useChat.getState().items.at(-1)!;
  };
  it("says it after a cancel, instead of 'Nothing further was run'", async () => {
    expect(await run(cancelled)).toMatchObject({ kind: "assistant", text: CANCEL });
  });
  it("says it after a timeout", async () => {
    const item = await run(failed);
    if (item.kind !== "error") throw new Error(item.kind);
    render(<ErrorCard item={item} onRetry={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent(TIMEOUT);
  });
  it.each([[{}], [{ message: "Something else" }], [{ process_left: true }], [{ process_left: "yes", message: "x" }]])("keeps the old text for %j", async (extra) => {
    expect(await run(ev(2, "cancelled", { reason: "cancelled_by_user", ...extra }))).toMatchObject({ text: "Stopped. Nothing further was run." });
  });
});

describe("the drawing wizard", () => {
  it.each([[cancelled, CANCEL, "status"], [failed, TIMEOUT, "alert"]])("shows the text of the job", (e, text, role) => {
    render(<JobProgress progress={onEvent(WAITING, e)} busy={false} again="Again." />);
    expect(screen.getByRole(role)).toHaveTextContent(text);
  });
  it("shows it when measuring the part ran out of time", () => {
    expect(measuringText(new ApiError(504, "EXECUTION_TIMEOUT", TIMEOUT, true, "c"))).toBe(TIMEOUT);
    expect(measuringText(new ApiError(504, "EXECUTION_TIMEOUT", "x", true, "c"))).toBe("Measuring the part took too long and was stopped.");
  });
});

describe("the job page", () => {
  const show = async (job: Record<string, unknown>, events: JobEvent[]) => {
    h.job = { id: "job_1", kind: "request", created_at: "2026-12-28T12:00:00Z", started_at: null, finished_at: null, error: null, ...job };
    h.events = events;
    render(<MemoryRouter initialEntries={["/projects/p/jobs/job_1"]}><ToastProvider><Routes><Route path="projects/:projectId/jobs/:jobId" element={<JobPage />} /></Routes></ToastProvider></MemoryRouter>);
    return screen.findByRole("log", { name: "Job log" });
  };
  it.each([["cancelled", null, cancelled, CANCEL], ["failed", error, failed, TIMEOUT]])("shows it for a %s job, with the number in the log", async (status, err, e, text) => {
    const log = await show({ status, error: err }, [ev(1, "queued"), e]);
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(await within(log).findByText(/process 4711/)).toHaveTextContent(text);
  });
  it("shows no such text for an ordinary cancel", async () => {
    const log = await show({ status: "cancelled" }, [ev(1, "queued"), ev(2, "cancelled", { reason: "cancelled_by_user" })]);
    expect(await within(log).findByText("Cancelled by a person")).toBeVisible();
    expect(screen.getByText(/cancelled cancelled_by_user/)).not.toHaveTextContent("process");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
