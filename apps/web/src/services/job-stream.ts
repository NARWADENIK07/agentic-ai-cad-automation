/**
 * Live job events (C10) over the WebSocket `/api/v1/ws/jobs/{id}?after=N`.
 * - The access token goes in the first message, never in the URL.
 * - A dropped socket is reopened with the last sequence seen, so nothing is missed and, because every event is
 *   also filtered by sequence here, nothing is delivered twice.
 * - After `RETRIES` failed reconnects the stream falls back to polling `GET .../events?after=N`.
 */
import { chatApi, type JobEvent } from "./chat-api";
import { useAuth } from "../stores/auth";

const TERMINAL = new Set(["completed", "failed", "cancelled"]);
const RETRIES = 4;
const POLL_MS = 1500;

export interface JobStream {
  close: () => void;
}

export interface StreamOptions {
  projectId: string;
  jobId: string;
  after: number;
  onEvent: (event: JobEvent) => void;
  /** `reconnecting` while the socket is down, `live` when events flow, `closed` after a terminal event or close(). */
  onState?: (state: "live" | "reconnecting" | "closed") => void;
}

export function followJob(options: StreamOptions): JobStream {
  const { projectId, jobId, onEvent, onState } = options;
  let last = options.after;
  let stopped = false;
  let socket: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let failures = 0;

  const finish = () => {
    stopped = true;
    onState?.("closed");
  };
  const deliver = (event: JobEvent) => {
    if (stopped || event.sequence <= last) return;
    last = event.sequence;
    failures = 0;
    onEvent(event);
    if (TERMINAL.has(event.type)) {
      socket?.close();
      finish();
    }
  };

  const poll = async () => {
    if (stopped) return;
    try {
      for (const event of await chatApi.events(projectId, jobId, last)) deliver(event);
      onState?.("live");
    } catch {
      onState?.("reconnecting");
    }
    if (!stopped) timer = setTimeout(poll, POLL_MS);
  };

  const open = () => {
    if (stopped) return;
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${scheme}://${location.host}/api/v1/ws/jobs/${jobId}?after=${last}`);
    socket = ws;
    ws.onopen = () => {
      const token = useAuth.getState().accessToken;
      if (token) ws.send(JSON.stringify({ token }));
    };
    ws.onmessage = (message) => {
      let data: unknown;
      try {
        data = JSON.parse(String(message.data));
      } catch {
        return;
      }
      if (data && typeof data === "object" && "error" in data) return; // the close handler reconnects or polls
      onState?.("live");
      deliver(data as JobEvent);
    };
    ws.onclose = () => {
      if (stopped || socket !== ws) return;
      onState?.("reconnecting");
      failures += 1;
      if (failures > RETRIES) {
        void poll();
        return;
      }
      timer = setTimeout(open, Math.min(500 * failures, 4000));
    };
  };

  open();
  return {
    close: () => {
      stopped = true;
      clearTimeout(timer);
      socket?.close();
      onState?.("closed");
    },
  };
}
