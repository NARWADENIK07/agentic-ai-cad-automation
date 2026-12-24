import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { ApiError } from "../../services/api";
import { adminApi, type Rev } from "../../services/admin-api";
import { drawingCreateApi, type DrawingOptions } from "../../services/drawing-create-api";
import { followJob, type JobStream } from "../../services/job-stream";
import { can } from "../workspace/model";
import { useProject } from "../workspace/Projects";
import { Async, Empty, Loading, Page, useLoad } from "../workspace/ui";
import { RevisionStep, SheetStep, StandardStep, SummaryStep, TextsStep, ViewsStep } from "./WizardSteps";
import { STEPS, WAITING, buildRequest, emptyForm, firstBadStep, onEvent, problems, type Form, type Progress } from "./wizard-model";
import "./drawings.css";

/** 429 and 504 have a text of their own; a part the server refuses has only the server's reason, and no Retry. */
function OptionsError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const text = error.status === 429 ? "Other parts are being measured right now." : error.status === 504 ? "Measuring the part took too long and was stopped." : error.message;
  const again = error.retryable || error.status === 429 || error.status === 0 || error.status >= 500;
  return (
    <div role="alert" className="note note--danger" data-testid="options-error">
      <p>{text}{again ? " Your entries are kept." : ""}</p>
      {again && <Button variant="secondary" onClick={onRetry}>Retry</Button>}
    </div>
  );
}

interface Run { job: string; name: string; progress: Progress }

function Wizard({ projectId, part, revisions, head }: { projectId: string; part: string; revisions: Rev[]; head: string | null }) {
  const navigate = useNavigate();
  const [form, setForm] = useState<Form>(() => emptyForm(head ?? revisions[0]!.id));
  const [step, setStep] = useState(0);
  // The fields that were wrong when Next was pressed. Others show no error, however empty: nobody was there yet.
  const [marked, setMarked] = useState<string[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const moved = useRef(false);
  const stream = useRef<JobStream | null>(null);
  // One key for one request, kept until the server has answered: a double click or a second try makes one drawing.
  const sent = useRef<{ body: string; key: string } | null>(null);

  const load = useLoad(() => drawingCreateApi.options(projectId, part, { revision: form.revision, standard: form.standard, sheet: form.sheet }), `options:${projectId}:${part}:${form.revision}:${form.standard}:${form.sheet}`);
  const [last, setLast] = useState<DrawingOptions | null>(null);
  useEffect(() => { if (load.data) setLast(load.data); }, [load.data]);
  // The last good answer stays, so the choices do not vanish while the next one is read.
  const options = load.data ?? last;
  const ready = load.data !== null && !load.loading && load.error === null;

  useEffect(() => { if (moved.current) title.current?.focus(); }, [step]);
  useEffect(() => () => stream.current?.close(), []);

  const set = (change: Partial<Form>) => {
    setForm((f) => ({ ...f, ...change }));
    if (change.notes && change.notes.length < form.notes.length) setMarked((m) => m.filter((id) => !id.startsWith("note:")));
  };
  const go = (to: number) => { moved.current = true; setMarked([]); setError(null); setStep(to); };
  const errors = options ? Object.fromEntries(Object.entries(problems(step, form, options)).filter(([id]) => marked.includes(id))) : {};
  const complete = (): boolean => {
    if (!ready || !options) return false;
    const wrong = Object.keys(problems(step, form, options));
    if (wrong.length === 0) return true;
    setMarked(wrong);
    setTimeout(() => body.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
    return false;
  };
  const next = () => { if (complete()) go(step + 1); };

  const busy = sending || run?.progress.state === "waiting" || run?.progress.state === "running";
  const create = async () => {
    if (busy || !options || !complete()) return;
    const request = buildRequest(form, options);
    const text = JSON.stringify(request);
    if (sent.current?.body !== text) sent.current = { body: text, key: crypto.randomUUID() };
    setSending(true);
    setError(null);
    setRun(null);
    try {
      const made = await drawingCreateApi.create(projectId, part, request, sent.current.key);
      sent.current = null;
      setRun({ job: made.job_id, name: made.drawing_name, progress: WAITING });
      stream.current?.close();
      stream.current = followJob({
        projectId, jobId: made.job_id, after: 0,
        onEvent: (e) => {
          setRun((r) => r && { ...r, progress: onEvent(r.progress, e) });
          if (e.type === "completed") navigate(`/projects/${projectId}/documents/${encodeURIComponent(made.drawing_name)}`);
        },
      });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The drawing could not be started. Retry in a moment.");
    } finally {
      setSending(false);
    }
  };
  const cancel = async () => {
    try {
      await adminApi.cancelJob(projectId, run!.job);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The job could not be cancelled. Retry in a moment.");
    }
  };

  const bad = options ? firstBadStep(form, options) : -1;
  const props = options && { form, set, options, errors };
  const progress = run?.progress;
  return (
    <div className="wizard" data-testid="wizard">
      <ol className="wizard__steps" aria-label="Steps">
        {STEPS.map((s, i) => <li key={s} aria-current={i === step ? "step" : undefined} data-done={i < step}><span className="wizard__number">{i + 1}</span><span className="wizard__name">{s}</span></li>)}
      </ol>
      <h2 ref={title} tabIndex={-1} className="section wizard__title"><span className="muted">Step {step + 1} of {STEPS.length}</span> {STEPS[step]}</h2>
      {load.error && <OptionsError error={load.error} onRetry={load.reload} />}
      <div ref={body} className="wizard__body" aria-busy={load.loading}>
        {step === 0 && <RevisionStep form={form} set={set} revisions={revisions} head={head} options={ready ? options : null} />}
        {props && step === 1 && <StandardStep {...props} />}
        {props && step === 2 && <SheetStep {...props} />}
        {props && step === 3 && <ViewsStep {...props} />}
        {props && step === 4 && <TextsStep {...props} />}
        {props && step === 5 && <SummaryStep {...props} locked={busy} />}
        {load.loading && <div className="wizard__measuring"><p className="muted" role="status">Measuring the part…</p>{!options && <Loading rows={2} />}</div>}
      </div>
      {step === 5 && bad >= 0 && bad < 5 && <div role="alert" className="note note--danger"><p>Something is missing in step {bad + 1}, {STEPS[bad]}.</p><Button variant="secondary" onClick={() => go(bad)}>Go to step {bad + 1}</Button></div>}
      {error && <p role="alert" className="note note--danger">{error}</p>}
      {progress && (
        <section aria-label="Progress" className={`note ${progress.state === "failed" ? "note--danger" : ""}`} data-testid="wizard-progress" data-state={progress.state}>
          <p role={progress.state === "failed" ? "alert" : "status"}>{progress.state === "running" ? `Step ${progress.step} of ${progress.steps}: ${progress.text}` : progress.text}</p>
          {busy && <progress aria-label="Making the drawing" max={progress.steps || 1} value={progress.steps ? progress.step : undefined} />}
          {busy && <p className="muted">If you leave this page, the drawing will still be made. The list of jobs shows when it is ready.</p>}
          {busy && !sending && <Button variant="secondary" onClick={() => void cancel()}>Cancel</Button>}
          {(progress.state === "failed" || progress.state === "cancelled") && <p className="muted">Your entries are kept. You can change them and create the drawing again.</p>}
        </section>
      )}
      <div className="wizard__nav">
        {step > 0 && <Button variant="secondary" disabled={busy} onClick={() => go(step - 1)}>Back</Button>}
        {step < 5 && !load.error && <Button variant="primary" disabled={!ready} onClick={next}>Next</Button>}
        {step === 5 && !load.error && !(bad >= 0 && bad < 5) && <Button variant="primary" disabled={!ready || busy} onClick={() => void create()}>{busy ? "Creating…" : "Create drawing"}</Button>}
      </div>
    </div>
  );
}

/** `/projects/{id}/documents/{part}/drawing/new`: engineer and above; the server checks the role again. */
export function DrawingWizardPage() {
  const { projectId = "", name = "" } = useParams();
  const project = useProject(projectId);
  const doc = useLoad(() => adminApi.document(projectId, name), `doc:${projectId}:${name}`);
  const revs = useLoad(() => adminApi.revisions(projectId, name), `revs:${projectId}:${name}`);
  const rows = revs.data ? [...revs.data].sort((a, b) => b.number - a.number) : [];
  return (
    <Page title={`Create a drawing of ${name}`} back={{ to: `/projects/${projectId}/documents/${encodeURIComponent(name)}`, label: name }}>
      <Async state={project}>
        {(p) => !can(p.role, "create_drawing") ? <Empty>Your role can look at drawings but not create them. Ask an engineer or an admin.</Empty> : (
          <Async state={doc}>
            {(d) => <Async state={revs}>{() => (rows.length === 0 ? <Empty>This document has no revisions yet.</Empty> : <Wizard key={name} projectId={projectId} part={name} revisions={rows} head={d.head_revision_id} />)}</Async>}
          </Async>
        )}
      </Async>
    </Page>
  );
}
