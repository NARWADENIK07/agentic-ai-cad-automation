import { create } from "zustand";
import type { ArtifactView, Plan, Report, RequestView } from "../services/chat-api";
import { useLayout } from "./layout";

export type ArtifactTab = "preview" | "tree" | "checks" | "files" | "history";

/** What the right panel shows: the result of the last finished request (F17). */
export interface Shown {
  projectId: string;
  requestId: string;
  documentName: string | null;
  report: Report;
  plan: Plan | null;
  artifacts: ArtifactView[];
}

interface ArtifactState {
  shown: Shown | null;
  tab: ArtifactTab;
  /** Request ids the panel already opened for, so closing it is respected until a new result arrives. */
  openedFor: string[];
  setTab: (tab: ArtifactTab) => void;
  /** Called with a finished request view. Opens the panel once per request that has something to show. */
  show: (projectId: string, view: RequestView, options?: { open?: boolean }) => void;
  clear: () => void;
}

export function hasResult(view: RequestView): boolean {
  return Boolean(view.report && view.awaiting === null && view.status === "completed" && ((view.artifacts?.length ?? 0) > 0 || view.report.validated.length > 0));
}

export const useArtifacts = create<ArtifactState>((set, get) => ({
  shown: null,
  tab: "preview",
  openedFor: [],
  setTab: (tab) => set({ tab }),
  show: (projectId, view, options = {}) => {
    if (!hasResult(view) || !view.report) return;
    const first = !get().openedFor.includes(view.id);
    set({
      shown: { projectId, requestId: view.id, documentName: view.plan?.document_name ?? null, report: view.report, plan: view.plan, artifacts: view.artifacts ?? [] },
      ...(first ? { tab: "preview" as const, openedFor: [...get().openedFor, view.id] } : {}),
    });
    if (first && options.open !== false) useLayout.getState().openPanel();
  },
  clear: () => set({ shown: null }),
}));

/** The preview mesh of the shown result, if any. */
export const previewOf = (shown: Shown | null): ArtifactView | null => shown?.artifacts.find((a) => a.kind === "preview_mesh") ?? null;
