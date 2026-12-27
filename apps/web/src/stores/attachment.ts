/** The drawing attached to the next message (F34). It is stored and read by a job; Send waits until it is read. */
import { create } from "zustand";
import type { AttachedDrawing } from "../features/chat/model";
import { ApiError } from "../services/api";
import { chatApi, type PublicError } from "../services/chat-api";
import { intakeApi } from "../services/intake-api";
import { followJob, type JobStream } from "../services/job-stream";

export const MAX_BYTES = 20 * 1024 * 1024;

export interface Attachment {
  name: string;
  /** `stopping`: the reading cannot be interrupted, it ends first and is then thrown away. */
  state: "uploading" | "reading" | "stopping" | "ready" | "failed";
  projectId: string | null;
  drawingId: string | null;
  jobId: string | null;
  values: number;
  problem: string | null;
}

interface AttachmentState {
  file: Attachment | null;
  attach: (file: File, project: () => Promise<string>) => Promise<void>;
  /** Take the file off the message. A reading is stopped; a drawing that was read stays in the project. */
  remove: () => Promise<void>;
  /** The drawing for the message that is sent now; the composer is empty afterwards. */
  take: () => AttachedDrawing | null;
  clear: () => void;
}

let stream: JobStream | null = null;
let turn = 0; // answers for a file that is no longer attached are dropped

export const useAttachment = create<AttachmentState>((set, get) => {
  const patch = (next: Partial<Attachment>) => set((s) => (s.file ? { file: { ...s.file, ...next } } : s));
  const failed = (problem: string) => patch({ state: "failed", problem });

  const clear = () => {
    turn += 1;
    stream?.close();
    stream = null;
    set({ file: null });
  };

  return {
    file: null,
    clear,

    attach: async (file, project) => {
      clear();
      const mine = turn;
      set({ file: { name: file.name, state: "uploading", projectId: null, drawingId: null, jobId: null, values: 0, problem: null } });
      if (file.size > MAX_BYTES) return failed("The file is larger than 20 MiB.");
      try {
        const projectId = await project();
        const { drawing_id, job_id } = await intakeApi.upload(projectId, file, crypto.randomUUID());
        if (mine !== turn) {
          void chatApi.cancel(projectId, job_id).catch(() => undefined); // removed while it was sent
          return;
        }
        patch({ state: "reading", projectId, drawingId: drawing_id, jobId: job_id });
        stream = followJob({
          projectId,
          jobId: job_id,
          after: 0,
          onEvent: (e) => {
            if (mine !== turn) return;
            if (e.type === "completed" && get().file?.state === "stopping") clear();
            else if (e.type === "completed") patch({ state: "ready", values: Number(e.payload.value_count ?? 0) });
            else if (e.type === "cancelled") clear();
            else if (e.type === "failed") failed((e.payload.error as PublicError | undefined)?.message ?? "The drawing could not be read.");
          },
        });
      } catch (e) {
        if (mine === turn) failed(e instanceof ApiError ? e.message : "The file was not uploaded. Try again.");
      }
    },

    remove: async () => {
      const file = get().file;
      if (file?.state !== "reading" || !file.projectId || !file.jobId) return clear();
      patch({ state: "stopping" });
      try {
        await chatApi.cancel(file.projectId, file.jobId);
      } catch {
        clear(); // it had ended already
      }
    },

    take: () => {
      const file = get().file;
      const drawing = file?.state === "ready" && file.drawingId ? { id: file.drawingId, name: file.name, deleted: false } : null;
      clear();
      return drawing;
    },
  };
});
