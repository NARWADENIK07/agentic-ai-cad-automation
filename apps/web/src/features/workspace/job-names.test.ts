import { describe, expect, it } from "vitest";
import type { JobEvent } from "../../services/chat-api";
import { conversationLink, eventText, jobName, shorten } from "./job-names";

const ev = (type: string, payload: Record<string, unknown> = {}) => ({ job_id: "j", sequence: 1, type, timestamp: "", payload }) as JobEvent;

describe("the steps of a job in words", () => {
  it.each([
    [ev("progress", { phase: "batch_item", index: 1, total: 3, status: "failed", document: "disc_60" }), "Part 2 of 3 (disc_60): failed"],
    [ev("progress", { node: "views", step: 4, steps: 11 }), "Drawing the views (step 4 of 11)"],
    [ev("progress", { phase: "resumed", worker: "w" }), "Continued after a restart"],
    [ev("failed"), "Failed: no reason was recorded"],
    [ev("cancelled", { reason: "a_later_reason" }), "Cancelled: a later reason"],
    [ev("a_later_type"), "a later type"],
  ])("%j", (event, text) => expect(eventText(event)).toBe(text));
});

it("puts a text of several lines on one line and shortens it only when it is long", () => {
  expect(shorten(" a plate\n\n with holes ")).toBe("a plate with holes");
  expect(shorten("x".repeat(80))).toBe("x".repeat(80));
  expect(shorten("x".repeat(81))).toBe(`${"x".repeat(80)}…`);
});

it("has no link and no invented name without a request", () => {
  expect(conversationLink("proj_1", null)).toBeNull();
  expect(jobName({ kind: "batch_run", created_at: "" }, null)).toBe("Batch run");
});
