import { useEffect, useId, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { IconButton } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { CloseIcon, PlusIcon, SendIcon, StopIcon } from "../../components/ui/icons";
import { Menu } from "../../components/ui/Menu";
import { TextArea } from "../../components/ui/TextArea";
import { adminApi } from "../../services/admin-api";
import { useAttachment } from "../../stores/attachment";
import { useAuth } from "../../stores/auth";
import { useChat } from "../../stores/chat";
import { useDraft } from "../../stores/draft";
import { useProjects } from "../../stores/projects";
import "../intake/intake.css";

const ADAPTER_LABEL: Record<string, string> = { freecad: "FreeCAD", mock: "Simulated CAD" };

/** "Draw in my FreeCAD window" (F57). Absent unless the server switched the live view on; off with the reason while FreeCAD cannot draw. */
function LiveSwitch() {
  const { live, drawLive, run, refreshLive, setDrawLive } = useChat();
  const why = useId();
  // Ask again when the user comes back from FreeCAD and when a run starts or ends.
  useEffect(() => {
    void refreshLive();
    const again = () => void refreshLive();
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, [run, refreshLive]);
  if (!live?.enabled) return null;
  const reason = live.available ? null : (live.reason ?? "FreeCAD cannot be reached.");
  return (
    <div className="composer__live">
      <label>
        <input type="checkbox" role="switch" checked={drawLive && live.available} disabled={!live.available} onChange={(e) => setDrawLive(e.target.checked)} aria-describedby={reason ? why : undefined} />
        Draw in my FreeCAD window
      </label>
      {reason && <span id={why} className="composer__why">{reason}</span>}
    </div>
  );
}

/** Where the text goes. The project's own model wins over the server's default (F36); asked again after each run. */
function useProjectModel() {
  const { model, projectId, run } = useChat();
  const [own, setOwn] = useState<{ project: string; model: typeof model } | null>(null);
  useEffect(() => {
    if (!projectId) return;
    let live = true;
    adminApi.project(projectId).then(
      (p) => live && setOwn(p.model ? { project: projectId, model: p.model } : null),
      () => undefined, // the chip keeps what it knows
    );
    return () => {
      live = false;
    };
  }, [projectId, run]);
  return own?.project === projectId ? own.model : model;
}

export const DRAWING_REQUEST = "Create a mounting plate from the attached drawing.";
const FILE_STATE = { uploading: "Uploading…", reading: "Reading…", stopping: "Stopping…" } as const;

/** The attached drawing: what happens to it, how much was read, or why it failed. */
function AttachedFile() {
  const { file, remove } = useAttachment();
  if (!file) return null;
  const said =
    file.state === "failed" ? file.problem
    : file.state === "ready" ? (file.values === 1 ? "1 value found" : `${file.values} values found`)
    : FILE_STATE[file.state];
  return (
    <div className={`attached ${file.state === "failed" ? "attached--failed" : ""}`} data-testid="attached" data-state={file.state}>
      <span className="attached__name">{file.name}</span>
      <span role="status">{said}</span>
      <IconButton aria-label={`Remove ${file.name}`} disabled={file.state === "stopping"} onClick={() => void remove()}>
        <CloseIcon />
      </IconButton>
    </div>
  );
}

/** The project new work goes to. Absent until its name is known. */
function CurrentProject() {
  const projectId = useChat((c) => c.projectId);
  const { items, loaded, load } = useProjects();
  const project = items.find((p) => p.id === projectId);
  const missing = loaded && projectId !== null && !project;
  // The chat makes the first project itself; the list was read before that.
  useEffect(() => {
    if (missing) void load();
  }, [missing, projectId, load]);
  if (!project) return null;
  return <p className="composer__project" data-testid="composer-project">Project: <Link to={`/projects/${project.id}`}>{project.name}</Link></p>;
}

/** Auto-growing field, attach menu, CAD system and model chips, Send that becomes Stop while a job runs (DESIGN_SYSTEM section 5). */
export function Composer({ placeholder = "Describe a part or a change…", initial = "" }: { placeholder?: string; initial?: string }) {
  // Unsent text stays with the person and the conversation when this page is left (F59).
  const { conversationId = "new" } = useParams();
  const person = useAuth((a) => a.profile?.id ?? "");
  const draft = `${person}/${conversationId}`;
  const text = useDraft((d) => d.texts[draft] ?? "");
  const setText = (next: string) => useDraft.getState().write(draft, next);
  const suggested = useRef(false);
  useEffect(() => {
    if (initial && !suggested.current) useDraft.getState().write(draft, initial);
    suggested.current = true;
  }, [initial, draft]);
  const { run, send, stop, adapter, project } = useChat();
  const model = useProjectModel();
  const { file, attach } = useAttachment();
  const navigate = useNavigate();
  const picker = useRef<HTMLInputElement>(null);
  const running = run === "running";
  // A file that is not read yet, or could not be read, is never left out silently: it blocks Send until it is ready or removed.
  const blocked = file !== null && file.state !== "ready";
  const read = file?.state === "ready" ? file.drawingId : null;
  useEffect(() => {
    const { texts, write } = useDraft.getState();
    if (read && !(texts[draft] ?? "").trim()) write(draft, DRAWING_REQUEST);
  }, [read, draft]);
  const submit = () => {
    const t = text.trim();
    if (!t || running || blocked) return;
    setText("");
    void send(t);
  };
  return (
    <form className="composer" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <CurrentProject />
      <AttachedFile />
      <input
        ref={picker}
        type="file"
        hidden
        data-testid="drawing-file"
        aria-label="Drawing file"
        accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
        onChange={(e) => {
          const chosen = e.target.files?.[0];
          e.target.value = ""; // the same file can be chosen again
          if (chosen) void attach(chosen, project);
        }}
      />
      <TextArea autoFocus={initial !== ""} aria-label="Describe a part or a change" placeholder={placeholder} value={text} onChange={(e) => setText(e.target.value)} onSubmit={submit} />
      <div className="composer__bar">
        <Menu
          label="Attach"
          up
          trigger={<PlusIcon />}
          items={[
            { id: "drawing", label: "Drawing (PDF, PNG or JPEG)", onSelect: () => picker.current?.click() },
            { id: "step", label: "STEP file (opens the import)", onSelect: () => void useProjects.getState().importPath().then((to) => navigate(to)) },
            { id: "doc", label: "Document (not available yet)", disabled: true, onSelect: () => undefined },
          ]}
        />
        <div className="composer__chips">
          {adapter && (
            <Chip aria-label={`CAD system: ${ADAPTER_LABEL[adapter] ?? adapter}, available`}>
              <span className="dot" aria-hidden="true" />
              {ADAPTER_LABEL[adapter] ?? adapter}
            </Chip>
          )}
          {model && <Chip aria-label={`Model: ${model.is_local ? "local" : "cloud"}`}>{model.is_local ? "Local model" : "Cloud model"}</Chip>}
        </div>
        {running ? (
          <IconButton className="send" aria-label="Stop" onClick={() => void stop()}>
            <StopIcon />
          </IconButton>
        ) : (
          <IconButton type="submit" className="send" aria-label="Send" disabled={!text.trim() || blocked}>
            <SendIcon />
          </IconButton>
        )}
      </div>
      <LiveSwitch />
    </form>
  );
}
