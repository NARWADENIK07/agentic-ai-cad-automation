/** Pure helpers for the project screens (F18): who may do what, labels, diff summary. No React, no network. */
import type { Diff, JobState, Role } from "../../services/admin-api";

export type Capability = "create_project" | "import" | "rollback" | "cancel_job" | "create_drawing" | "edit_drawing" | "delete_upload" | "edit_knowledge" | "read_audit" | "manage_members" | "read_environment" | "manage_models" | "read_usage";

const RANK: Record<Role, number> = { viewer: 0, reviewer: 1, engineer: 2, admin: 3, owner: 4 };
const NEEDS: Record<Capability, Role> = {
  create_project: "engineer",
  import: "engineer",
  rollback: "engineer",
  cancel_job: "engineer",
  create_drawing: "engineer",
  edit_drawing: "engineer",
  delete_upload: "engineer",
  edit_knowledge: "engineer",
  read_audit: "reviewer",
  manage_members: "admin",
  read_environment: "admin",
  manage_models: "admin",
  read_usage: "reviewer",
};

/**
 * Whether the UI shows an action. Mirrors `backend/app/auth/permissions.py`; it only hides controls. The server
 * still checks every call, so a wrong answer here can never grant anything.
 */
export function can(role: Role | string | null | undefined, capability: Capability): boolean {
  if (!role || !(role in RANK)) return false;
  if (capability === "read_usage" && role === "engineer") return false; // the one action a reviewer has and an engineer has not
  return RANK[role as Role] >= RANK[NEEDS[capability]];
}

export const ACTIVE: ReadonlySet<JobState> = new Set<JobState>(["queued", "started", "approval_required", "needs_clarification"]);
export const isActive = (s: JobState): boolean => ACTIVE.has(s);

export const JOB_LABEL: Record<JobState, string> = {
  queued: "Queued",
  started: "Running",
  approval_required: "Waiting for approval",
  needs_clarification: "Waiting for your answer",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const JOB_TONE: Record<JobState, "neutral" | "selected" | "warning" | "success" | "danger"> = {
  queued: "neutral",
  started: "selected",
  approval_required: "warning",
  needs_clarification: "warning",
  completed: "success",
  failed: "danger",
  cancelled: "neutral",
};

export const ROLE_LABEL: Record<Role, string> = { owner: "Owner", admin: "Admin", engineer: "Engineer", reviewer: "Reviewer", viewer: "Viewer" };

export const KIND_LABEL: Record<string, string> = { initial: "Imported or created", promote: "Approved change", rollback: "Rolled back", overwrite: "Overwritten" };

/** US dollars; small amounts keep enough digits to be more than zero. */
export function formatUsd(value: number): string {
  if (value === 0) return "$0.00";
  return value < 0.0001 ? "under $0.0001" : `$${value.toFixed(value < 1 ? 4 : 2)}`;
}

export function formatWhen(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** Only the time of day, with seconds: the steps of one job. */
export function formatClock(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleTimeString(undefined, { timeStyle: "medium" });
}

export function formatDuration(from: string | null, to: string | null): string {
  if (!from) return "—";
  const ms = (to ? Date.parse(to) : Date.now()) - Date.parse(from);
  if (!Number.isFinite(ms) || ms < 0) return "—";
  const s = ms / 1000;
  return s < 60 ? `${s.toFixed(1)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}

/** A check value as text; numbers keep their unit. */
export function showValue(value: unknown, unit: string | null): string {
  if (value === null || value === undefined) return "not measured";
  const text = typeof value === "number" ? String(Number(value.toFixed(4))) : Array.isArray(value) ? value.join(", ") : String(value);
  return unit ? `${text} ${unit}` : text;
}

export interface DiffSummary {
  changed: number;
  total: number;
  sizeDelta: number;
  line: string;
}

export function summarizeDiff(diff: Diff): DiffSummary {
  const changed = diff.checks.filter((c) => c.changed).length;
  const sizeDelta = diff.metadata.size_bytes.to - diff.metadata.size_bytes.from;
  const line = diff.from.id === diff.to.id ? "Both sides are the same revision." : changed === 0 ? "No check changed between these revisions." : `${changed} of ${diff.checks.length} checks changed.`;
  return { changed, total: diff.checks.length, sizeDelta, line };
}

/** Audit filters to query parameters: a day picker value becomes the start or end of that UTC day. */
export function auditQuery(f: { kind: string; actor: string; since: string; until: string }): Record<string, string> {
  return {
    kind: f.kind.trim(),
    actor: f.actor.trim(),
    since: f.since ? `${f.since}T00:00:00+00:00` : "",
    until: f.until ? `${f.until}T23:59:59.999999+00:00` : "",
  };
}

/** A file picked in the desktop shell (C17 `openFileDialog` shape) turned into a `File`, or `null` when the detail is not valid. */
export function fileFromDesktop(detail: unknown): File | null {
  if (typeof detail !== "object" || detail === null) return null;
  const { name, data_base64: data } = detail as { name?: unknown; data_base64?: unknown };
  if (typeof name !== "string" || typeof data !== "string" || !name || name.length > 255) return null;
  try {
    const raw = atob(data);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    return new File([bytes], name);
  } catch {
    return null;
  }
}
