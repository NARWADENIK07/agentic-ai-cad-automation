/**
 * Chat state (F16). One conversation is open at a time; each message is one agent request and one background job.
 * Items are built from two sources only: the C10 job events (progress rows, pause and finish markers) and the request
 * view fetched when an event says something needs the user (clarification, plan, result). Every event is applied once:
 * `lastSequence` rejects repeats, so a reconnect can replay without duplicating a card.
 */
import { create } from "zustand";
import { ApiError } from "../services/api";
import { chatApi, LIVE_ADAPTER, type Diagnostics, type JobEvent, type LiveView, type PublicError, type RequestView } from "../services/chat-api";
import { followJob, type JobStream } from "../services/job-stream";
import { processLeftText } from "../services/process-left";
import type { Decision } from "../services/intake-api";
import { hasResult, useArtifacts } from "./artifacts";
import { useAttachment } from "./attachment";
import { useAuth } from "./auth";
import { buildOperations, COPY, NODE_LABEL, tolerancesOf, type AttachedDrawing, type ChatItem } from "../features/chat/model";
import { leadOf } from "../features/knowledge/model";

const PROJECT_KEY = "cadstudio.project";
/** "Draw in my FreeCAD window" is remembered per user, like the theme. */
const liveKey = () => `cadstudio.drawLive.${useAuth.getState().profile?.id ?? ""}`;
const SKIP_NODES = new Set(["clarify", "approval"]); // the user's turn, not agent work

type Run = "idle" | "running" | "waiting";
type StreamState = "live" | "reconnecting" | "closed";
export interface Recent {
  conversationId: string;
  title: string;
}

interface ChatState {
  projectId: string | null;
  conversationId: string | null;
  requestId: string | null;
  jobId: string | null;
  lastSequence: number;
  run: Run;
  stream: StreamState;
  items: ChatItem[];
  announcement: string;
  notice: string | null; // toast text for the last user action ("Approved")
  recents: Recent[];
  model: Diagnostics["model"];
  usedModel: RequestView["model"]; // what answered the open request (F36)
  adapters: string[];
  adapter: string | null;
  live: LiveView | null; // null until the server has answered
  drawLive: boolean; // what the user chose; it applies only while `live.available`
  loading: boolean;

  init: () => Promise<void>;
  /** Sends the text with the attached drawing. `again` names the drawing of a repeated request instead. */
  send: (text: string, again?: AttachedDrawing | null) => Promise<void>;
  answer: (answers: Record<string, string> | null) => Promise<void>;
  /** Decisions about the values of the drawing; `null` cancels the request. */
  decideDrawing: (decisions: Decision[] | null, unit?: "mm" | "in") => Promise<void>;
  /** The project new work goes to; made when there is none. */
  project: () => Promise<string>;
  approve: () => Promise<void>;
  reject: () => Promise<void>;
  edit: (answers: Record<string, string>) => Promise<void>;
  stop: () => Promise<void>;
  retry: () => Promise<void>;
  open: (conversationId: string) => Promise<void>;
  reset: () => void;
  /** The person has left: nothing of the chats stays here. */
  forget: () => void;
  /** What is known about `recents`: nothing is said about chats before the server has answered. */
  recentsState: "loading" | "ready" | "failed";
  refreshRecents: () => Promise<void>;
  refreshLive: () => Promise<void>;
  setDrawLive: (on: boolean) => void;
}

let streamHandle: JobStream | null = null;
let chain: Promise<void> = Promise.resolve();
let counter = 0;
const uid = (p: string) => `${p}-${++counter}`;

const initial = {
  projectId: null, conversationId: null, requestId: null, jobId: null, lastSequence: 0, run: "idle" as Run, stream: "closed" as StreamState,
  items: [] as ChatItem[], announcement: "", notice: null as string | null, loading: false, usedModel: null as RequestView["model"],
};

export const useChat = create<ChatState>((set, get) => {
  const patch = (fn: (items: ChatItem[]) => ChatItem[]) => set((s) => ({ items: fn(s.items) }));
  const push = (item: ChatItem) => patch((items) => [...items, item]);
  const say = (announcement: string) => set({ announcement });
  const lastPlan = () => [...get().items].reverse().find((i): i is Extract<ChatItem, { kind: "plan" }> => i.kind === "plan")?.approval.plan ?? null;

  /** The open progress row, or a new one. */
  const stepsRow = (at: string) => {
    const items = get().items;
    const last = items[items.length - 1];
    if (last?.kind === "steps" && last.live) return;
    push({ id: uid("steps"), kind: "steps", nodes: [], operations: [], open: false, startedAt: at, endedAt: null, live: true });
  };
  const addNode = (key: string, label: string, at: string) => {
    stepsRow(at);
    patch((items) =>
      items.map((i, n) => (n === items.length - 1 && i.kind === "steps" && i.live && !i.nodes.some((x) => x.key === key && x.label === label) ? { ...i, nodes: [...i.nodes, { key, label, at }] } : i)),
    );
  };
  const closeSteps = (at: string, operations?: ReturnType<typeof buildOperations>) =>
    patch((items) =>
      items.map((i) =>
        i.kind === "steps" && i.live ? { ...i, live: false, endedAt: at, operations: operations ?? i.operations }
        : i.kind === "drawing" && i.state === "busy" ? { ...i, state: "sent" as const, sent: [] } // the unit was all it needed; opened again if not
        : i,
      ),
    );

  const fetchView = async (): Promise<RequestView | null> => {
    const { projectId, requestId } = get();
    if (!projectId || !requestId) return null;
    try {
      const view = await chatApi.get(projectId, requestId);
      set({ usedModel: view.model ?? null });
      useArtifacts.getState().show(projectId, view); // a finished result opens the artifact panel once (F17)
      return view;
    } catch {
      return null;
    }
  };

  const fail = (error: PublicError, retryText: string | null) => {
    push({ id: uid("error"), kind: "error", error, retryText: error.retryable ? retryText : null });
    set({ run: "idle" });
    say(`Error. ${error.message}`);
  };
  const failFrom = (e: unknown, retryText: string | null) => {
    if (e instanceof ApiError) fail({ code: e.code, message: e.message, retryable: e.retryable, correlation_id: e.correlationId }, retryText);
    else fail({ code: "INTERNAL_ERROR", message: "Something went wrong in the app. Reload the page, then retry.", retryable: false }, null);
  };
  const lastUser = () => [...get().items].reverse().find((i): i is Extract<ChatItem, { kind: "user" }> => i.kind === "user") ?? null;
  const lastUserText = () => lastUser()?.text ?? null;

  /** The drawing of a request, from its view; the name is only in the view while its values wait, so a known one is kept. */
  const drawingOf = (v: RequestView): AttachedDrawing | null => {
    if (!v.drawing_id) return null;
const known = get().items.find((i) => i.kind === "user" && i.drawing?.id === v.drawing_id);
    return { id: v.drawing_id, name: v.drawing_confirmation?.source.name ?? (known?.kind === "user" ? known.drawing?.name : undefined) ?? "attached drawing", deleted: v.drawing_deleted ?? false };
  };
  const gateItem = (v: RequestView): ChatItem[] =>
    v.awaiting === "drawing_confirmation" && v.drawing_confirmation
      ? [{ id: `drawing-${v.id}`, kind: "drawing", requestId: v.id, drawingId: v.drawing_id ?? null, deleted: v.drawing_deleted ?? false, gate: v.drawing_confirmation, state: "open", sent: null }]
      : [];
  /** One card per request, always last. It keeps its id, so what the person entered stays when the server refuses a decision. */
  const showGate = (v: RequestView) => patch((items) => [...items.filter((i) => i.id !== `drawing-${v.id}`), ...gateItem(v)]);

  const process = async (e: JobEvent) => {
    if (e.sequence <= get().lastSequence) return;
    set({ lastSequence: e.sequence });
    const p = e.payload;
    switch (e.type) {
      case "queued":
      case "started":
        set({ run: "running" });
        stepsRow(e.timestamp);
        break;
      case "progress": {
        if (typeof p.node === "string" && !SKIP_NODES.has(p.node)) addNode(p.node, NODE_LABEL[p.node] ?? p.node.replace(/_/g, " "), e.timestamp);
        else if (p.phase === "resumed") {
          set({ run: "running" });
          stepsRow(e.timestamp);
        } else if (p.phase === "clarification_required") {
          closeSteps(e.timestamp);
          const view = await fetchView();
          if (view?.awaiting === "clarification" && view.questions.length > 0) {
            push({ id: `clar-${e.sequence}`, kind: "clarification", requestId: view.id, questions: view.questions, answered: null });
            set({ run: "waiting" });
            say(`${COPY.clarifyLead(view.questions.length)} ${view.questions[0]?.question ?? ""}`);
          }
        } else if (p.phase === "drawing_confirmation_required") {
          closeSteps(e.timestamp);
          const view = await fetchView();
          if (view?.awaiting === "drawing_confirmation" && view.drawing_confirmation) {
            showGate(view);
            set({ run: "waiting" });
            say(view.drawing_confirmation.notice ?? COPY.checkDrawing);
          }
        }
        break;
      }
      case "validation_started":
        addNode("validation", "Measuring the result", e.timestamp);
        break;
      case "approval_required": {
        closeSteps(e.timestamp);
        const view = await fetchView();
        if (view?.awaiting === "approval" && view.approval) {
          const approval = view.approval;
          patch((items) => items.map((i) => (i.kind === "plan" && i.decision === "pending" ? { ...i, decision: "edited" as const } : i)));
          push({ id: `plan-${e.sequence}`, kind: "plan", requestId: view.id, proposedBy: view.proposed_by?.name ?? null, approval, decision: "pending", drawing: drawingOf(view) });
          set({ run: "waiting" });
          say(COPY.planReady);
        }
        break;
      }
      case "completed": {
        const view = await fetchView();
        const rejected = p.outcome === "rejected";
        const plan = view?.plan ?? lastPlan();
        closeSteps(e.timestamp, view?.report && !rejected ? buildOperations(view.report, plan) : undefined);
        if (rejected) push({ id: uid("msg"), kind: "assistant", text: COPY.rejected, animate: true });
        else if (view?.answer) push({ id: `answer-${view.id}`, kind: "answer", answer: view.answer });
        else if (view?.report) {
          const r = view.report;
          const saved = r.revision ? ` Saved as revision r${String(r.revision.number).padStart(4, "0")}.` : "";
          push({ id: uid("msg"), kind: "assistant", text: `${r.outcome}${saved}`, animate: true });
          if (r.validated.length > 0) push({ id: uid("val"), kind: "validation", report: r, tolerances: tolerancesOf(plan) });
        }
        set({ run: "idle" });
        say(rejected ? COPY.rejected : view?.answer ? leadOf(view.answer) : "The job finished. Validation results are below.");
        void get().refreshRecents();
        break;
      }
      case "failed": {
        const view = await fetchView();
        closeSteps(e.timestamp, view?.report ? buildOperations(view.report, view.plan ?? lastPlan()) : undefined);
        const error = (p.error as PublicError | undefined) ?? { code: "INTERNAL_ERROR", message: "The job failed.", retryable: false };
        fail(error, lastUserText());
        break;
      }
      case "cancelled": {
        const text = processLeftText(p) ?? COPY.stopped;
        closeSteps(e.timestamp);
        push({ id: uid("msg"), kind: "assistant", text, animate: true });
        set({ run: "idle" });
        say(text);
        break;
      }
    }
  };

  const startStream = (jobId: string, after: number) => {
    streamHandle?.close();
    const { projectId } = get();
    if (!projectId) return;
    set({ jobId });
    streamHandle = followJob({
      projectId,
      jobId,
      after,
      onEvent: (event) => {
        chain = chain.then(() => process(event)).catch(() => undefined);
      },
      onState: (stream) => set({ stream }),
    });
  };

  const ensureStream = () => {
    const { jobId, lastSequence } = get();
    if (jobId && get().stream === "closed") startStream(jobId, lastSequence);
  };

  /** The working project, or null when the user has none: looking never creates one. One lookup at a time. */
  let projectLookup: Promise<string | null> | null = null;
  const findProject = (): Promise<string | null> => {
    const known = get().projectId;
    if (known) return Promise.resolve(known);
    projectLookup ??= (async () => {
      const projects = await chatApi.projects();
      const saved = localStorage.getItem(PROJECT_KEY);
      const chosen = projects.find((p) => p.id === saved) ?? projects[0];
      if (!chosen) return null;
      localStorage.setItem(PROJECT_KEY, chosen.id);
      set({ projectId: chosen.id });
      return chosen.id;
    })().finally(() => {
      projectLookup = null;
    });
    return projectLookup;
  };

  /** The project for new work, made when there is none. One at a time: a message and an upload must not each create one. */
  let projectMaking: Promise<string> | null = null;
  const ensureProject = (): Promise<string> => {
    projectMaking ??= (async () => {
      const found = await findProject();
      if (found) return found;
      const { id } = await chatApi.createProject("My designs");
      localStorage.setItem(PROJECT_KEY, id);
      set({ projectId: id });
      return id;
    })().finally(() => {
      projectMaking = null;
    });
    return projectMaking;
  };

  /** A finished or paused request from its view alone (history: no events are replayed). */
  const itemsFromView = (v: RequestView): ChatItem[] => {
    const out: ChatItem[] = [];
    const drawing = drawingOf(v);
    if (v.text) out.push({ id: `u-${v.id}`, kind: "user", text: v.text, drawing });
    out.push(...gateItem(v));
    if (v.awaiting === "clarification" && v.questions.length > 0) {
      out.push({ id: `clar-${v.id}`, kind: "clarification", requestId: v.id, questions: v.questions, answered: null });
    } else if (v.awaiting === "approval" && v.approval) {
      out.push({ id: `plan-${v.id}`, kind: "plan", requestId: v.id, proposedBy: v.proposed_by?.name ?? null, approval: v.approval, decision: "pending", drawing });
    } else if (v.plan) {
      const rejected = v.report?.outcome?.toLowerCase().startsWith("rejected") ?? false;
      out.push({ id: `plan-${v.id}`, kind: "plan", requestId: v.id, proposedBy: v.proposed_by?.name ?? null, approval: { plan: v.plan, plan_hash: "", policy: null }, decision: rejected ? "rejected" : "approved", drawing });
    }
    if (v.answer) out.push({ id: `answer-${v.id}`, kind: "answer", answer: v.answer });
    if (v.report && v.awaiting === null) {
      const steps = buildOperations(v.report, v.plan);
      if (steps.length > 0) out.push({ id: `s-${v.id}`, kind: "steps", nodes: [], operations: steps, open: false, startedAt: "", endedAt: "", live: false });
      out.push({ id: `a-${v.id}`, kind: "assistant", text: v.report.outcome, animate: false });
      if (v.report.validated.length > 0) out.push({ id: `v-${v.id}`, kind: "validation", report: v.report, tolerances: tolerancesOf(v.plan) });
    }
    if (v.error && v.job_status === "failed") out.push({ id: `e-${v.id}`, kind: "error", error: v.error, retryText: v.error.retryable ? v.text ?? null : null });
    return out;
  };

  /** Run a user command (clarify, approve, ...) against the current request. */
  const command = async (call: (project: string, request: string) => Promise<{ job_id: string }>, notice: string | null) => {
    const { projectId, requestId, jobId } = get();
    if (!projectId || !requestId) return;
    try {
      const accepted = await call(projectId, requestId);
      set({ run: "running", notice });
      if (accepted.job_id !== jobId) startStream(accepted.job_id, 0);
      else ensureStream();
    } catch (e) {
      if (e instanceof ApiError && e.code === "APPROVAL_REQUIRED") {
        // the plan changed since it was shown: show the new one instead of approving blindly
        const view = await fetchView();
        if (view?.approval) push({ id: uid("plan"), kind: "plan", requestId: view.id, proposedBy: view.proposed_by?.name ?? null, approval: view.approval, decision: "pending", drawing: drawingOf(view) });
      }
      failFrom(e, null);
      throw e;
    }
  };

  const setPlanDecision = (decision: "approved" | "rejected" | "edited") =>
    patch((items) => items.map((i) => (i.kind === "plan" && i.decision === "pending" ? { ...i, decision } : i)));
  /** A refused decision: the card is superseded when the plan changed, otherwise it can be decided again. */
  const undoDecision = (e: unknown) => {
    const stale = e instanceof ApiError && e.code === "APPROVAL_REQUIRED";
    patch((items) => {
      const last = items.map((i) => i.kind === "plan" && i.decision !== "pending").lastIndexOf(true);
      return items.map((i, n) => (n === last && i.kind === "plan" ? { ...i, decision: stale ? ("edited" as const) : ("pending" as const) } : i));
    });
  };

  return {
    ...initial,
    recents: [],
    recentsState: "loading",
    model: null,
    adapters: [],
    adapter: null,
    live: null,
    drawLive: false,

    project: ensureProject,

    refreshLive: async () => {
      try {
        const live = await chatApi.liveView();
        set({ live, drawLive: localStorage.getItem(liveKey()) === "on" });
      } catch {
        set({ live: null }); // without an answer nothing is sent to the window
      }
    },

    setDrawLive: (on) => {
      localStorage.setItem(liveKey(), on ? "on" : "off");
      set({ drawLive: on });
    },

    init: async () => {
      try {
        const d = await chatApi.diagnostics();
        set({ model: d.model, adapters: d.adapters, adapter: d.default_adapter ?? d.adapters[0] ?? null });
        await get().refreshRecents();
      } catch {
        /* the composer chips stay unknown; sending reports the real error */
      }
    },

    refreshRecents: async () => {
      try {
        const projectId = await findProject();
        if (!projectId) return set({ recents: [], recentsState: "ready" }); // no project yet: the first message makes it
        const seen = new Map<string, string>();
        const requests = await chatApi.list(projectId);
        if (get().projectId !== projectId) return; // another project was chosen meanwhile
        for (const r of [...requests].sort((a, b) => b.created_at.localeCompare(a.created_at))) if (!seen.has(r.conversation_id)) seen.set(r.conversation_id, r.title || r.text);
        set({ recents: [...seen].map(([conversationId, title]) => ({ conversationId, title })), recentsState: "ready" });
      } catch {
        set({ recentsState: "failed" }); // the sidebar keeps its last list
      }
    },

    send: async (text, again) => {
      const body = text.trim();
      if (!body || get().run === "running") return;
      const drawing = again === undefined ? useAttachment.getState().take() : again;
      push({ id: uid("user"), kind: "user", text: body, drawing });
      set({ run: "running", announcement: "" });
      try {
        const projectId = await ensureProject();
        const { live, drawLive, adapter, conversationId } = get();
        const target = drawLive && live?.available ? LIVE_ADAPTER : adapter;
        const accepted = await chatApi.create(projectId, body, conversationId, crypto.randomUUID(), target ?? undefined, ...(drawing ? [drawing.id] : []));
        chain = Promise.resolve();
        set({ conversationId: accepted.conversation_id ?? get().conversationId, requestId: accepted.id, lastSequence: 0, usedModel: null });
        startStream(accepted.job_id, 0);
        void get().refreshRecents();
      } catch (e) {
        failFrom(e, body);
      }
    },

    answer: async (answers) => {
      const cardId = [...get().items].reverse().find((i) => i.kind === "clarification" && i.answered === null)?.id;
      patch((items) => items.map((i) => (i.id === cardId && i.kind === "clarification" ? { ...i, answered: answers ?? {} } : i)));
      try {
        await command((p, r) => chatApi.clarify(p, r, answers), answers ? "Answered" : "Cancelled");
        if (answers === null) push({ id: uid("msg"), kind: "assistant", text: COPY.cancelledClarify, animate: true });
      } catch {
        /* already shown as an error card */
      }
    },

    decideDrawing: async (decisions, unit) => {
      const card = [...get().items].reverse().find((i) => i.kind === "drawing" && i.state === "open");
      if (!card) return;
      const mark = (state: "open" | "busy" | "sent" | "cancelled") =>
        patch((items) => items.map((i) => (i.id === card.id && i.kind === "drawing" ? { ...i, state, sent: state === "sent" ? decisions : null } : i)));
      mark(decisions === null ? "cancelled" : unit ? "busy" : "sent");
      try {
        await command((p, r) => chatApi.confirmDrawing(p, r, decisions, unit), decisions === null ? "Cancelled" : unit ? "Unit set" : "Sent");
        if (decisions === null) push({ id: uid("msg"), kind: "assistant", text: COPY.cancelledClarify, animate: true });
      } catch {
        mark("open"); // shown as an error card; what was entered stays
      }
    },

    approve: async () => {
      const plan = [...get().items].reverse().find((i) => i.kind === "plan" && i.decision === "pending");
      if (!plan || plan.kind !== "plan") return;
      setPlanDecision("approved");
      try {
        await command((p, r) => chatApi.approve(p, r, plan.approval.plan_hash), "Approved");
      } catch (e) {
        undoDecision(e); // shown as an error card; a changed plan arrives as a new card
      }
    },

    reject: async () => {
      setPlanDecision("rejected");
      try {
        await command((p, r) => chatApi.reject(p, r), "Rejected");
      } catch (e) {
        undoDecision(e);
      }
    },

    edit: async (answers) => {
      setPlanDecision("edited");
      try {
        await command((p, r) => chatApi.edit(p, r, answers), "Edited");
      } catch (e) {
        undoDecision(e);
      }
    },

    stop: async () => {
      const { projectId, jobId } = get();
      if (!projectId || !jobId) return;
      try {
        await chatApi.cancel(projectId, jobId);
        ensureStream();
        set({ notice: "Stopped" });
      } catch (e) {
        failFrom(e, null);
      }
    },

    retry: async () => {
      const user = lastUser();
      if (!user) return;
      patch((items) => items.filter((i) => i.kind !== "error"));
      set({ run: "idle" });
      patch((items) => items.slice(0, items.map((i) => i.kind).lastIndexOf("user")));
      await get().send(user.text, user.drawing ?? null);
    },

    open: async (conversationId) => {
      streamHandle?.close();
      chain = Promise.resolve();
      set({ ...initial, loading: true, conversationId, projectId: get().projectId, recents: get().recents });
      useArtifacts.getState().clear();
      useAttachment.getState().clear();
      try {
        const projectId = await ensureProject();
        const requests = (await chatApi.list(projectId)).filter((r) => r.conversation_id === conversationId).sort((a, b) => a.created_at.localeCompare(b.created_at));
        const views: RequestView[] = [];
        for (const r of requests) views.push(await chatApi.get(projectId, r.id));
        const last = views[views.length - 1];
        const latest = [...views].reverse().find(hasResult);
        if (latest) useArtifacts.getState().show(projectId, latest, { open: false }); // history: show, do not pop the panel open
        if (!last) {
          set({ loading: false, items: [{ id: uid("assistant"), kind: "assistant", text: COPY.nothingLoaded, animate: false }] });
          return;
        }
        const active = last.job_status === "queued" || last.job_status === "started";
        const items = views.flatMap((v, n) => (active && n === views.length - 1 ? itemsFromView({ ...v, awaiting: null, report: null, plan: null, error: null }).slice(0, 1) : itemsFromView(v)));
        const run: Run = active ? "running" : last.awaiting ? "waiting" : "idle";
        set({ usedModel: last.model ?? null, items, requestId: last.id, jobId: last.job_id, run, loading: false });
        if (last.job_id) {
          if (active) startStream(last.job_id, 0);
          else {
            const events = await chatApi.events(projectId, last.job_id, 0);
            set({ lastSequence: events[events.length - 1]?.sequence ?? 0 });
          }
        }
      } catch (e) {
        set({ loading: false });
        failFrom(e, null);
      }
    },

    reset: () => {
      streamHandle?.close();
      streamHandle = null;
      chain = Promise.resolve();
      useArtifacts.getState().clear();
      useAttachment.getState().clear();
      set({ ...initial, projectId: get().projectId });
    },

    forget: () => {
      get().reset();
      projectLookup = projectMaking = null; // their answers are dropped, so the next person must not wait for them
      set(useChat.getInitialState());
    },
  };
});

/** Test hook: wait until every queued event has been applied. */
export const settled = (): Promise<void> => chain;
