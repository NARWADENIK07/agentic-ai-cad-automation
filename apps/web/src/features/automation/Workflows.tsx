import { useEffect, useMemo, useState, type ChangeEvent, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Details } from "../../components/ui/Details";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { automationApi, type DryRun, type RunView, type WorkflowRow } from "../../services/automation-api";
import { JOB_LABEL, JOB_TONE, isActive } from "../workspace/model";
import { ProjectNav, useProject } from "../workspace/Projects";
import { Async, Empty, ErrorNote, Page, useLoad } from "../workspace/ui";
import { PlanReview } from "./PlanReview";
import { CANNOT_RUN, NOT_CERTIFIED, bounds, canRunWorkflow, checkValues, download, resultText, typedValues } from "./model";

const message = (e: unknown): string => (e instanceof ApiError ? e.message : "Something went wrong. Retry in a moment.");
const POLL_MS = 1500;

export function WorkflowsPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const list = useLoad(() => automationApi.workflows(projectId), `workflows:${projectId}`);
  const role = project.data?.role ?? null;
  const toast = useToast();
  const [error, setError] = useState<string | null>(null);
  const onFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError(null);
    try {
      await automationApi.importWorkflow(projectId, await file.text());
      toast.show("Imported workflow");
      list.reload();
    } catch (err) {
      setError(message(err)); // the file is untrusted: the server's check says what is wrong
    }
  };
  return (
    <Page title="Workflows" back={{ to: `/projects/${projectId}`, label: project.data?.name ?? "Project" }}>
      <ProjectNav projectId={projectId} role={role} />
      <p className="muted">A workflow is a saved set of modeling steps with named parameters. Running one makes a new document and still asks for approval.</p>
      {canRunWorkflow(role) && (
        <label className="field field--inline">
          <span>Import a workflow file</span>
          <input className="input" type="file" accept="application/json,.json" onChange={(e) => void onFile(e)} />
        </label>
      )}
      {error && <div role="alert" className="note note--danger"><p>{error}</p></div>}
      <Async state={list}>
        {(rows) =>
          rows.length === 0 ? (
            <Empty>No workflows yet.{canRunWorkflow(role) ? " Import a workflow file to add one." : role ? " An engineer or an admin can import a workflow file." : ""}</Empty>
          ) : (
            <table className="table table--stack" aria-label="Workflows">
              <thead><tr><th scope="col">Name</th><th scope="col">Version</th><th scope="col">Steps</th><th scope="col">Parameters</th></tr></thead>
              <tbody>
                {rows.map((w) => (
                  <tr key={w.id}>
                    <th scope="row"><Link to={`/projects/${projectId}/workflows/${w.id}`}>{w.name}</Link></th>
                    <td data-label="Version"><span className="mono">v{w.version}</span></td>
                    <td data-label="Steps">{w.step_count}</td>
                    <td data-label="Parameters">{w.parameters.map((p) => p.label).join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        }
      </Async>
    </Page>
  );
}

function ParamForm({ w, raw, setRaw, errors }: { w: WorkflowRow; raw: Record<string, string>; setRaw: (r: Record<string, string>) => void; errors: Record<string, string> }) {
  return (
    <fieldset className="fieldset">
      <legend>Parameters</legend>
      <p className="muted">A blank field uses the default of the workflow. The plan marks it as assumed.</p>
      {w.parameters.map((p) => (
        <label className="field" key={p.id}>
          <span>{p.label} <span className="muted mono">{bounds(p)}</span></span>
          <input
            className="input mono"
            inputMode="decimal"
            value={raw[p.id] ?? ""}
            placeholder={p.default === null ? "Needed" : `Default ${p.default}`}
            aria-invalid={errors[p.id] ? true : undefined}
            aria-describedby={errors[p.id] ? `err-${p.id}` : undefined}
            onChange={(e) => setRaw({ ...raw, [p.id]: e.target.value })}
          />
          {errors[p.id] && <span id={`err-${p.id}`} className="muted" role="alert">{errors[p.id]}</span>}
        </label>
      ))}
    </fieldset>
  );
}

export function WorkflowPage() {
  const { projectId = "", workflowId = "" } = useParams();
  const project = useProject(projectId);
  const wf = useLoad(() => automationApi.workflow(projectId, workflowId), `workflow:${workflowId}`);
  const [raw, setRaw] = useState<Record<string, string>>({});
  const [name, setName] = useState("");
  const [dry, setDry] = useState<DryRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [asked, setAsked] = useState(false);
  const toast = useToast();
  const navigate = useNavigate();
  const role = project.data?.role ?? null;
  const checked = useMemo(() => (wf.data ? checkValues(wf.data.parameters, raw) : { values: {}, errors: {} }), [wf.data, raw]);
  const typed = typedValues(checked, raw);
  const mayRun = canRunWorkflow(role);
  const valid = Object.keys(checked.errors).length === 0;
  const shownErrors = asked ? checked.errors : {};
  useEffect(() => setDry(null), [raw, name]);

  const guard = async (work: () => Promise<void>) => {
    setAsked(true);
    if (!valid) return;
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  };
  const doc = name.trim() || undefined;
  const onDry = () => guard(async () => setDry(await automationApi.dryRun(projectId, workflowId, typed, doc)));
  const onRun = () => guard(async () => {
    const run = await automationApi.run(projectId, workflowId, typed, doc, crypto.randomUUID());
    navigate(`/projects/${projectId}/workflow-runs/${run.job_id}`);
  });
  const onMacro = () => guard(async () => {
    const out = await automationApi.macro(projectId, workflowId, typed, doc);
    download(`${wf.data?.name ?? "workflow"}.py`, out.text, "text/x-python");
    toast.show("Downloaded macro");
  });
  const onExport = async () => {
    try {
      const out = await automationApi.exportWorkflow(projectId, workflowId);
      download(`${wf.data?.name ?? "workflow"}.workflow.json`, out.text, "application/json");
      toast.show("Exported workflow");
    } catch (e) {
      setError(message(e));
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); if (mayRun) void onDry(); };

  return (
    <Page title={wf.data?.name ?? "Workflow"} back={{ to: `/projects/${projectId}/workflows`, label: "Workflows" }}>
      <Async state={wf}>
        {(w) => (
          <>
            <p className="muted">{w.description || "No description."}</p>
            <ul className="facts">
              <li>Version <span className="mono">v{w.version}</span> · {w.step_count} {w.step_count === 1 ? "step" : "steps"}</li>
              {w.limitations.map((l) => <li key={l}>{l}</li>)}
            </ul>
            <Details><p className="mono muted">{w.operations.join(", ")}</p></Details>
            {role && !mayRun && <p className="note">{CANNOT_RUN}</p>}
            <form className="form" onSubmit={submit} aria-label="Workflow values">
              <ParamForm w={w} raw={raw} setRaw={setRaw} errors={shownErrors} />
              <label className="field">
                <span>New document name (optional)</span>
                <input className="input mono" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
              </label>
              <div className="toolbar">
                {mayRun && (
                  <>
                    <Button variant="secondary" type="submit" disabled={busy}>Check plan</Button>
                    <Button variant="primary" disabled={busy} onClick={() => void onRun()}>Run</Button>
                    <Link className="ui-button ui-button--secondary" to={`/projects/${projectId}/batches/new?workflow=${w.id}`}>Run as a batch</Link>
                  </>
                )}
                <Button variant="secondary" disabled={busy} onClick={() => void onMacro()}>Download macro</Button>
                <Button variant="secondary" onClick={() => void onExport()}>Export workflow</Button>
              </div>
            </form>
            {error && <div role="alert" className="note note--danger"><p>{error}</p></div>}
            {dry && (
              <section aria-label="Plan check" className="note plan-review">
                <p><Chip tone={dry.can_run ? "success" : "danger"}>{dry.can_run ? "Can run" : "Cannot run"}</Chip> {dry.policy.approval_required ? "Approval needed before it runs." : "Runs without approval."}</p>
                {dry.problem && <p role="alert">{dry.problem.message}</p>}
                <PlanReview key={dry.plan_hash} plan={dry.plan} planHash={dry.plan_hash} policy={dry.policy} />
                <p className="muted">Nothing was created. The macro and this check do not include approval or validation; a run does.</p>
              </section>
            )}
          </>
        )}
      </Async>
    </Page>
  );
}

export function WorkflowRunPage() {
  const { projectId = "", jobId = "" } = useParams();
  const [run, setRun] = useState<RunView | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const project = useProject(projectId);
  const role = project.data?.role ?? null;

  const load = useMemo(() => async () => {
    try {
      setRun(await automationApi.runView(projectId, jobId));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "INTERNAL_ERROR", "Something went wrong. Retry in a moment."));
    }
  }, [projectId, jobId]);
  useEffect(() => void load(), [load]);
  // Poll while the job works; it waits (no polling) at the approval, and restarts after a decision.
  const status = run?.status;
  useEffect(() => {
    if (!status || !isActive(status) || status === "approval_required") return;
    const t = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(t);
  }, [status, load]);

  const decide = async (approve: boolean) => {
    if (!run?.approval) return;
    setBusy(true);
    try {
      const v = await automationApi.decide(projectId, jobId, approve, run.approval.plan_hash);
      toast.show(approve ? "Approved" : "Rejected");
      setRun(v);
    } catch (e) {
      toast.show(message(e));
    } finally {
      setBusy(false);
    }
  };
  const canDecide = role === "reviewer" || role === "engineer" || role === "admin" || role === "owner";
  return (
    <Page title="Workflow run" back={{ to: `/projects/${projectId}/workflows`, label: "Workflows" }}>
      {error && <ErrorNote error={error} />}
      {run && (
        <>
          <p><Chip tone={JOB_TONE[run.status]} data-testid="run-status">{JOB_LABEL[run.status]}</Chip></p>
          <Details><p className="mono muted">{run.id}</p></Details>
          {run.error && <div role="alert" className="note note--danger"><p>{run.error.message}</p></div>}
          {run.approval && (
            <section aria-label="Approval" className="note plan-review">
              <PlanReview key={run.approval.plan_hash} plan={run.approval.plan} planHash={run.approval.plan_hash} policy={run.approval.policy} actions={canDecide ? (ready) => (
                <div className="toolbar">
                  <Button variant="primary" disabled={busy || !ready} aria-describedby={ready ? undefined : "confirm-hint"} onClick={() => void decide(true)}>Approve and run</Button>
                  <Button variant="secondary" disabled={busy} onClick={() => void decide(false)}>Reject</Button>
                </div>
              ) : undefined} />
              {!canDecide && <p className="muted">A reviewer or above approves this run.</p>}
            </section>
          )}
          {run.status === "completed" && run.result && (
            <p>Saved a revision. <Chip tone={run.result.validation_status === "pass" ? "success" : "warning"}>{resultText(run.result.validation_status)}</Chip> {run.document && <Link to={`/projects/${projectId}/documents/${run.document}`}>Open {run.document}</Link>}</p>
          )}
          <p className="muted">{NOT_CERTIFIED}</p>
        </>
      )}
    </Page>
  );
}
