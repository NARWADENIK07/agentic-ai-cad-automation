import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { WarnIcon } from "../../components/ui/icons";
import { ApiError } from "../../services/api";
import { adminApi } from "../../services/admin-api";
import { drawingsApi, type LayoutAccepted, type Sheet } from "../../services/drawings-api";
import { followJob, type JobStream } from "../../services/job-stream";
import { revisionTag } from "../artifacts/model";
import { can } from "../workspace/model";
import { useProject } from "../workspace/Projects";
import { Async, Empty, Page, useLoad } from "../workspace/ui";
import { JobProgress } from "./JobProgress";
import { SheetFrames } from "./SheetFrames";
import { FieldError, tied, Field } from "./fields";
import { MAX_FIELD_LENGTH, MAX_NOTES, MAX_NOTE_LENGTH, NO_EDITS, SCALE_LABELS, TOLERANCES, at, buildPatch, canJudge, changeList, coordinate, editProblems, editableFields, fieldValue, isAuto, isShown, marks, newScale, notesOf, viewRows, type Edits, type ViewRow } from "./edit-model";
import { fieldLabel, staleText } from "./model";
import { Warnings } from "./parts";
import { WAITING, measuringText, onEvent, oneLine, type Progress } from "./wizard-model";
import "./drawings.css";

/** Below this width nothing is dragged: a frame is too small for a finger (owner, web plan). */
const NARROW = "(max-width: 640px)";
function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW).matches);
  useEffect(() => {
    const query = window.matchMedia(NARROW);
    const change = () => setNarrow(query.matches);
    query.addEventListener("change", change);
    return () => query.removeEventListener("change", change);
  }, []);
  return narrow;
}

interface FormProps { sheet: Sheet; rows: ViewRow[]; edits: Edits; set: (change: Partial<Edits>) => void; errors: Record<string, string>; locked: boolean }

function ViewFields({ row, number, wrong, edits, set, errors, locked, touch }: Omit<FormProps, "sheet" | "rows"> & { row: ViewRow; number: number; wrong?: string[]; touch: (id: string) => void }) {
  const shown = isShown(row, edits);
  const auto = isAuto(row, edits);
  const place = (value: Edits["positions"][string]) => set({ positions: { ...edits.positions, [row.id]: value } });
  return (
    <fieldset className="fieldset edit-view" disabled={locked} data-testid={`view-${row.id}`}>
      <legend>{number}. {row.name}</legend>
      <label className="radio"><input type="checkbox" checked={shown} onChange={(e) => set({ visible: { ...edits.visible, [row.id]: e.target.checked } })} {...tied(`show:${row.id}`, errors)} />On the sheet</label>
      <FieldError id={`show:${row.id}`} errors={errors} />
      {shown && (
        <>
          <label className="radio"><input type="checkbox" checked={auto} onChange={(e) => place(e.target.checked ? "auto" : {})} />Let the app place it</label>
          {!auto && (
            <div className="edit-view__xy">
              {(["x", "y"] as const).map((axis) => (
                <Field key={axis} id={`${axis}:${row.id}`} label={`${axis} (mm)`} errors={errors}>
                  <input className="input" inputMode="decimal" autoComplete="off" value={coordinate(row, edits, axis)} onBlur={() => touch(`${axis}:${row.id}`)}
                    onChange={(e) => { const now = edits.positions[row.id]; place({ ...(now === "auto" ? {} : now), [axis]: e.target.value }); }} {...tied(`${axis}:${row.id}`, errors)} aria-label={`${row.name} ${axis} (mm)`} />
                </Field>
              ))}
            </div>
          )}
          {auto && row.center === null && <p className="muted">It was hidden in an earlier revision. The app finds a place for it.</p>}
          {wrong && <ul className="plain-list edit-view__wrong" aria-label={`Problems of ${row.name}`}>{wrong.map((w) => <li key={w} className="status"><WarnIcon />{w}</li>)}</ul>}
        </>
      )}
    </fieldset>
  );
}

function TextFields({ sheet, edits, set, errors, locked }: Omit<FormProps, "rows">) {
  const notes = notesOf(sheet, edits);
  const field = (f: string, value: string) => set({ fields: { ...edits.fields, [f]: value } });
  return (
    <>
      <fieldset className="fieldset" disabled={locked}><legend>Title block</legend>
        <div className="wizard__grid">
          {editableFields(sheet).map((f) => (
            <Field key={f} id={f} label={fieldLabel(f)} errors={errors}>
              <input className="input" type={f === "date_of_issue" ? "date" : "text"} maxLength={MAX_FIELD_LENGTH} autoComplete="off" value={fieldValue(sheet, edits, f)} onChange={(e) => field(f, e.target.value)} {...tied(f, errors)} />
            </Field>
          ))}
          <label className="field"><span>General tolerance</span>
            <select className="input" value={fieldValue(sheet, edits, "general_tolerance")} onChange={(e) => field("general_tolerance", e.target.value)}>{TOLERANCES.map((t) => <option key={t}>{t}</option>)}</select>
          </label>
        </div>
      </fieldset>
      <fieldset className="fieldset" disabled={locked}><legend>Notes</legend>
        {notes.length === 0 && <p className="muted">No notes.</p>}
        {notes.map((n, i) => (
          <div key={i} className="wizard__note">
            <Field id={`note:${i}`} label={`Note ${i + 1}`} errors={errors}>
              <textarea className="input input--lines" rows={2} value={n} maxLength={MAX_NOTE_LENGTH} onChange={(e) => set({ notes: notes.map((x, k) => (k === i ? oneLine(e.target.value) : x)) })} {...tied(`note:${i}`, errors)} />
            </Field>
            <Button variant="ghost" onClick={() => set({ notes: notes.filter((_, k) => k !== i) })} aria-label={`Remove note ${i + 1}`}>Remove</Button>
          </div>
        ))}
        {notes.length < MAX_NOTES && <Button variant="secondary" onClick={() => set({ notes: [...notes, ""] })}>Add a note</Button>}
      </fieldset>
    </>
  );
}

interface Run { job: string; accepted: LayoutAccepted; progress: Progress }

function Editor({ projectId, sheet, earlier, edits, setEdits, reload, loading }: { projectId: string; sheet: Sheet; earlier: Sheet[]; edits: Edits; setEdits: (e: Edits) => void; reload: () => void; loading: boolean }) {
  const narrow = useNarrow();
  const [marked, setMarked] = useState<string[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [run, setRun] = useState<Run | null>(null);
  const first = useRef(sheet.revision.id);
  const body = useRef<HTMLDivElement>(null);
  const stream = useRef<JobStream | null>(null);
  const sent = useRef<{ body: string; key: string } | null>(null); // one key per change until the server has answered
  useEffect(() => () => stream.current?.close(), []);

  const rows = viewRows(sheet, earlier);
  const wrong = marks(sheet, rows, edits);
  const changes = changeList(sheet, rows, edits);
  const all = editProblems(sheet, rows, edits);
  const errors = Object.fromEntries(Object.entries(all).filter(([id]) => marked.includes(id)));
  const progress = run?.progress;
  const busy = sending || progress?.state === "waiting" || progress?.state === "running";
  const done = progress?.state === "completed";
  const home = `/projects/${projectId}/documents/${encodeURIComponent(sheet.document)}`;

  const set = (change: Partial<Edits>) => {
    setEdits({ ...edits, ...change });
    setError(null); // the answer was about the edits as they were sent
    if (change.notes && change.notes.length < notesOf(sheet, edits).length) setMarked((m) => m.filter((id) => !id.startsWith("note:")));
  };
  const move = (id: string, to: [number, number] | null) => {
    const { [id]: _, ...rest } = edits.positions;
    set({ positions: to ? { ...rest, [id]: at(to) } : rest });
  };

  const apply = async () => {
    if (busy || loading) return;
    if (Object.keys(all).length) {
      setMarked(Object.keys(all));
      setTimeout(() => body.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
      return;
    }
    const patch = buildPatch(sheet, rows, edits);
    const text = JSON.stringify(patch);
    if (sent.current?.body !== text) sent.current = { body: text, key: crypto.randomUUID() };
    setSending(true);
    setError(null);
    setRun(null);
    try {
      const accepted = await drawingsApi.changeLayout(projectId, sheet.document, patch, sent.current.key);
      sent.current = null;
      setRun({ job: accepted.job_id, accepted, progress: WAITING });
      stream.current?.close();
      stream.current = followJob({
        projectId, jobId: accepted.job_id, after: 0,
        onEvent: (e) => {
          // Somebody saved a revision while this one was being drawn.
          if (e.type === "failed" && (e.payload.error as { code?: string } | undefined)?.code === "CONFLICT") { setRun(null); setConflict(true); return; }
          setRun((r) => r && { ...r, progress: onEvent(r.progress, e) });
        },
      });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setConflict(true);
      else setError(e instanceof ApiError ? (measuringText(e) ?? e.message) : "The change could not be sent. Retry in a moment.");
    } finally {
      setSending(false);
    }
  };
  const cancel = async () => {
    try { await adminApi.cancelJob(projectId, run!.job); } catch (e) { setError(e instanceof ApiError ? e.message : "The job could not be cancelled. Retry in a moment."); }
  };

  const again = run?.accepted.placed_again ?? [];
  const nameOf = (id: string) => rows.find((r) => r.id === id)?.name ?? id;
  const answer = run && (
    <JobProgress progress={run.progress} busy={busy} onCancel={() => void cancel()} again="Your changes are kept. You can change them and apply again.">
      {again.length > 0 && <p data-testid="placed-again">These views did not fit any more, so the app placed them again: {again.map(nameOf).join(", ")}.</p>}
      {run.accepted.warnings.length > 0 && <Warnings warnings={run.accepted.warnings} label="Warnings for the new revision" />}
      {done && <Link className="ui-button ui-button--primary" to={home}>Open the drawing</Link>}
    </JobProgress>
  );
  if (done) return <div className="wizard editor">{answer}</div>;

  const locked = busy;
  const stale = staleText(sheet);
  return (
    <div className="wizard editor" data-testid="editor" ref={body}>
      {sheet.revision.id !== first.current && !loading && <p role="status" className="note" data-testid="rebased">This is now revision {revisionTag(sheet.revision.number)}. Your changes are kept and lie on top of it. Check them in the list before you apply.</p>}
      {stale && <div className="note sheet__warning"><span className="status"><WarnIcon /><strong>Out of date</strong></span><p>{stale} A change here draws the same part revision again.</p></div>}
      <SheetFrames sheet={sheet} rows={rows} edits={edits} marks={wrong} still={narrow} locked={locked} onMove={move} />
      <p id="frames-help" className="muted">{narrow ? "Each frame shows where a view goes. Move a view with the number fields below." : "Drag a frame to move its view. Or select the frame and press an arrow key: 5 mm, or 1 mm with Shift. Escape puts it back. The number fields below do the same."} The picture changes only after you apply.</p>
      {!sheet.layout_frames && <p className="note">This drawing was made before the sizes of its views were stored, so no frames are shown. The number fields work, and the server checks the positions.</p>}
      {newScale(sheet, edits) && <p className="note" data-testid="not-judged">The views have another size at {newScale(sheet, edits)}. Only the server can check now whether they fit. The app places its own views again; a view that a person placed stays.</p>}
      {canJudge(sheet, edits) && notesOf(sheet, edits).length !== sheet.notes.length && <p className="note">Another number of notes changes the space for the views. The server checks it.</p>}
      <section aria-labelledby="edit-views" className="sheet__section">
        <h2 id="edit-views" className="section">Views</h2>
        <p className="muted">x and y are the center of the view in mm, from the lower left corner of the sheet.</p>
        <div className="edit-views">{rows.map((r, i) => <ViewFields key={r.id} row={r} number={i + 1} wrong={wrong[r.id]} edits={edits} set={set} errors={errors} locked={locked} touch={(id) => setMarked((m) => [...m, id])} />)}</div>
        {errors.views && <p role="alert" className="wizard__error">{errors.views}</p>}
        <label className="field edit-scale"><span>Scale</span>
          <select className="input" disabled={locked} value={edits.scale ?? sheet.scale.drawn} onChange={(e) => set({ scale: e.target.value })}>{SCALE_LABELS.map((s) => <option key={s} value={s}>{s}{s === sheet.scale.drawn ? " (now)" : ""}</option>)}</select>
        </label>
      </section>
      <TextFields sheet={sheet} edits={edits} set={set} errors={errors} locked={locked} />
      <section aria-labelledby="edit-changes" className="sheet__section">
        <h2 id="edit-changes" className="section">Your changes</h2>
        {changes.length === 0 ? <p className="muted">No changes yet.</p> : <ul className="facts" aria-label="Your changes">{changes.map((c) => <li key={c} className="sheet__text">{c}</li>)}</ul>}
        {Object.keys(wrong).length > 0 && <div className="note sheet__warning" data-testid="may-refuse"><span className="status"><WarnIcon /><strong>Does not fit</strong></span><p>{Object.keys(wrong).map(nameOf).join(", ")}: see the marks above. This position may be refused.</p></div>}
        {conflict && (
          <div role="alert" className="note note--danger" data-testid="conflict">
            <p>Someone else changed this drawing after you opened it. Nothing was saved, and your changes are kept.</p>
            <Button variant="secondary" onClick={() => { setConflict(false); reload(); }}>Load the new revision</Button>
          </div>
        )}
        {error && <p role="alert" className="note note--danger">{error}</p>}
        {answer}
        <div className="wizard__nav">
          <Button variant="primary" disabled={busy || loading || conflict || changes.length === 0 && Object.keys(all).length === 0} onClick={() => void apply()}>{busy ? "Applying…" : "Apply"}</Button>
          <Button variant="secondary" disabled={busy || edits === NO_EDITS} onClick={() => { setEdits(NO_EDITS); setMarked([]); setError(null); }}>Undo all changes</Button>
        </div>
        <p className="muted">Apply makes a new revision. The revision you see now stays in the history.</p>
      </section>
    </div>
  );
}

/** `/projects/{id}/documents/{drawing}/drawing/edit`: engineer and above, the current revision only; the server checks both. */
export function DrawingEditorPage() {
  const { projectId = "", name = "" } = useParams();
  const project = useProject(projectId);
  const may = can(project.data?.role, "edit_drawing");
  const [edits, setEdits] = useState<Edits>(NO_EDITS); // here, so that they outlive a failed reload
  const sheet = useLoad(() => (may ? drawingsApi.sheet(projectId, name) : Promise.resolve(null)), `edit:${projectId}:${name}:${may}`);
  const head = sheet.data?.revision.id;
  // A view hidden in an earlier revision can be shown again.
  const earlier = useLoad(async () => {
    if (!head) return [];
    const others = (await adminApi.revisions(projectId, name)).filter((r) => r.id !== head).sort((a, b) => b.number - a.number);
    return Promise.all(others.map((r) => drawingsApi.sheet(projectId, name, r.id)));
  }, `earlier:${projectId}:${name}:${head ?? ""}`);
  return (
    <Page title={`Edit ${name}`} back={{ to: `/projects/${projectId}/documents/${encodeURIComponent(name)}`, label: name }} wide>
      <Async state={project}>
        {() => !may ? <Empty>Your role can look at drawings but not change them. Ask an engineer or an admin.</Empty> : (
          <Async state={sheet}>
            {(s) => s && (s.stale_reason === "source_missing" ? <Empty>{staleText(s)} It cannot be drawn again, so it cannot be changed.</Empty> : (
              <>
                {earlier.error && <p className="note">The earlier revisions could not be read, so views hidden before are not listed.</p>}
                <Editor projectId={projectId} sheet={s} earlier={earlier.data ?? []} edits={edits} setEdits={setEdits} reload={sheet.reload} loading={sheet.loading} />
              </>
            ))}
          </Async>
        )}
      </Async>
    </Page>
  );
}
