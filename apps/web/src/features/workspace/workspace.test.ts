import { describe, expect, it } from "vitest";
import type { Diff } from "../../services/admin-api";
import { ACTIVE, auditQuery, can, formatDuration, showValue, summarizeDiff } from "./model";

describe("can: role to visible action", () => {
  it("viewer sees no destructive or admin action", () => {
    for (const c of ["create_project", "import", "rollback", "cancel_job", "read_audit", "manage_members", "read_environment"] as const) expect(can("viewer", c)).toBe(false);
  });
  it("reviewer reads the audit log but changes nothing", () => {
    expect(can("reviewer", "read_audit")).toBe(true);
    expect(can("reviewer", "rollback")).toBe(false);
    expect(can("reviewer", "cancel_job")).toBe(false);
  });
  it("engineer works, admin and owner administer", () => {
    expect(can("engineer", "rollback") && can("engineer", "import") && can("engineer", "cancel_job")).toBe(true);
    expect(can("engineer", "manage_members")).toBe(false);
    expect(can("admin", "manage_members") && can("owner", "read_environment")).toBe(true);
  });
  it("unknown or missing role allows nothing", () => {
    expect(can(null, "rollback")).toBe(false);
    expect(can("wizard", "rollback")).toBe(false);
  });
});

describe("helpers", () => {
  it("knows which job states are active", () => {
    expect([...ACTIVE].sort()).toEqual(["approval_required", "needs_clarification", "queued", "started"]);
  });
  it("shows values with units and says when not measured", () => {
    expect(showValue(120.00001, "mm")).toBe("120 mm");
    expect(showValue(null, "mm")).toBe("not measured");
    expect(showValue([1, 2], null)).toBe("1, 2");
  });
  it("turns filter days into inclusive UTC bounds and drops empty values", () => {
    const q = auditQuery({ kind: " a ", actor: "", since: "2026-12-01", until: "2026-12-02" });
    expect(q.kind).toBe("a");
    expect(q.since).toBe("2026-12-01T00:00:00+00:00");
    expect(q.until!.startsWith("2026-12-02T23:59:59")).toBe(true);
    expect(auditQuery({ kind: "", actor: "", since: "", until: "" }).since).toBe("");
  });
  it("formats durations", () => {
    expect(formatDuration("2026-12-15T10:00:00Z", "2026-12-15T10:00:02.5Z")).toBe("2.5 s");
    expect(formatDuration("2026-12-15T10:00:00Z", "2026-12-15T10:02:05Z")).toBe("2 min 5 s");
    expect(formatDuration(null, null)).toBe("—");
  });
  it("summarizes a diff", () => {
    const rev = (id: string, number: number) => ({ id, number }) as Diff["from"];
    const diff = {
      document: "d", from: rev("a", 1), to: rev("b", 2),
      metadata: { size_bytes: { from: 100, to: 150 }, validation_status: { from: "pass", to: "warn" }, operations_added: [], operations_removed: [] },
      checks: [{ id: "x", unit: null, changed: true, from: null, to: null }, { id: "y", unit: null, changed: false, from: null, to: null }],
      parameters: "not_recorded",
    } as Diff;
    expect(summarizeDiff(diff)).toMatchObject({ changed: 1, total: 2, sizeDelta: 50, line: "1 of 2 checks changed." });
    expect(summarizeDiff({ ...diff, checks: [], to: diff.from }).line).toBe("Both sides are the same revision.");
  });
});
