import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Details } from "../../components/ui/Details";
import { Dialog } from "../../components/ui/Dialog";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { automationApi, type BatchView, type WorkflowRow } from "../../services/automation-api";
import { ProjectNav, useProject } from "../workspace/Projects";
import { Async, Empty, ErrorNote, Page, useLoad } from "../workspace/ui";
import { BATCH_LABEL, BATCH_TONE, CANNOT_RUN, ITEM_LABEL, ITEM_TONE, MAX_ITEMS, NOT_CERTIFIED, batchLive, batchName, batchOpen, canConfirmBatch, canRunWorkflow, checkItems, countMatches, parseTable, progressLine, resultText, runAtIso, valueLine } from "./model";
import { formatWhen } from "../workspace/model";

const message = (e: unknown): string => (e instanceof ApiError ? e.message : "Something went wrong. Retry in a moment.");
const POLL_MS = 1500;

export function BatchesPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const list = useLoad(() => automationApi.batches(projectId), `batches:${projectId}`);
  const workflows = useLoad(() => automationApi.workflows(projectId), `workflows:${projectId}`);
  const nameOf = (b: BatchView) => batchName(workflows.data?.find((w) => w.id === b.workflow_id)?.name, b.created_at);
  const role = project.data?.role ?? null;
  const live = list.data?.some((b) => batchLive(b.status)) ?? false;
  const reload = list.reload;
  useEffect(() => {
    if (!live) return;
    const t = setInterval(reload, POLL_MS * 2);
    return () => clearInterval(t);
  }, [live, reload]);
  return (
    <Page title="Batches" back={{ to: `/projects/${projectId}`, label: project.data?.name ?? "Project" }} actions={canRunWorkflow(role) ? <Link className="ui-button ui-button--primary" to={`/projects/${projectId}/batches/new`}>New batch</Link> : undefined}>
      <ProjectNav projectId={projectId} role={role} />
      <Async state={list}>
        {(rows) =>
          rows.length === 0 ? (
            <Empty>No batches yet. A batch runs one workflow with many sets of values and makes one new document for each.</Empty>
          ) : (
            <table className="table table--stack" aria-label="Batches">
              <thead><tr><th scope="col">Batch</th><th scope="col">Status</th><th scope="col">Created</th></tr></thead>
              <tbody>
                {rows.map((b) => (
                  <tr key={b.id}>
                    <th scope="row"><Link aria-label={`${nameOf(b)}, ${formatWhen(b.created_at)}`} to={`/projects/${projectId}/batches/${b.id}`}>{nameOf(b)}</Link></th>
                    <td data-label="Status"><Chip tone={BATCH_TONE[b.status]}>{BATCH_LABEL[b.status]}</Chip></td>
                    <td data-label="Created">{formatWhen(b.created_at)}</td>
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

export function NewBatchPage() {
  const { projectId = "" } = useParams();
  const [search] = useSearchParams();
  const project = useProject(projectId);
  const workflows = useLoad(() => automationApi.workflows(projectId), `workflows:${projectId}`);
  const [chosen, setChosen] = useState(search.get("workflow") ?? "");
  const [rows, setRows] = useState<Record<string, string>[]>([{}]);
  const [paste, setPaste] = useState("");
  const [prefix, setPrefix] = useState("");
  const [stopFirst, setStopFirst] = useState(false);
  const [runAt, setRunAt] = useState("");
  const [asked, setAsked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const wf: WorkflowRow | undefined = workflows.data?.find((w) => w.id === chosen) ?? (workflows.data?.length === 1 ? workflows.data[0] : undefined);
  const checked = useMemo(() => (wf ? checkItems(wf.parameters, rows) : null), [wf, rows]);

  const applyPaste = () => {
    if (!wf) return;
    const t = parseTable(paste, wf.parameters);
    if (t.error) setError(t.error);
    else { setError(null); setRows(t.rows); }
  };
  const set = (i: number, id: string, value: string) => setRows(rows.map((r, k) => (k === i ? { ...r, [id]: value } : r)));
  const submit = async () => {
    setAsked(true);
    if (!wf || !checked?.ok) return;
    setBusy(true);
    setError(null);
    try {
      const b = await automationApi.createBatch(projectId, { workflow_id: wf.id, items: checked.items, stop_on_first_failure: stopFirst, ...(prefix.trim() ? { document_prefix: prefix.trim() } : {}), ...(runAtIso(runAt) ? { run_at: runAtIso(runAt)! } : {}) }, crypto.randomUUID());
      navigate(`/projects/${projectId}/batches/${b.id}`);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  };
  const role = project.data?.role ?? null;
  return (
    <Page title="New batch" back={{ to: `/projects/${projectId}/batches`, label: "Batches" }} wide>
      <Async state={workflows}>
        {(all) =>
          role && !canRunWorkflow(role) ? <Empty>{CANNOT_RUN}</Empty> : all.length === 0 ? <Empty>A batch needs a workflow, and this project has none yet. See <Link to={`/projects/${projectId}/workflows`}>Workflows</Link>.</Empty> : (
            <div className="form">
              <label className="field field--inline">
                <span>Workflow</span>
                <select className="input" value={wf?.id ?? ""} onChange={(e) => setChosen(e.target.value)}>
                  <option value="" disabled>Choose a workflow</option>
                  {all.map((w) => <option key={w.id} value={w.id}>{w.name} (v{w.version})</option>)}
                </select>
              </label>
              {wf && checked && (
                <>
                  <p className="muted">A blank field uses the default that it shows.</p>
                  <table className={`table batch-items ${wf.parameters.length > 5 ? "batch-items--blocks" : ""}`} aria-label="Items">
                    <thead>
                      <tr><th scope="col">#</th>{wf.parameters.map((p) => <th scope="col" key={p.id}>{p.label}{p.unit ? ` (${p.unit})` : ""}</th>)}<th scope="col"><span className="sr-only">Remove</span></th></tr>
                    </thead>
                    <tbody>
                      {rows.map((row, i) => (
                        <tr key={i}>
                          <th scope="row"><span className="batch-items__label">Item </span>{i + 1}</th>
                          {wf.parameters.map((p) => {
                            const err = asked ? checked.errors[i]?.[p.id] : undefined;
                            return (
                              <td key={p.id}>
                                <span className="batch-items__label" aria-hidden="true">{p.label}{p.unit ? ` (${p.unit})` : ""}</span>
                                <input className="input mono" aria-label={`${p.label}, item ${i + 1}`} inputMode="decimal" value={row[p.id] ?? ""} placeholder={p.default === null ? "" : String(p.default)} aria-invalid={err ? true : undefined} title={err} onChange={(e) => set(i, p.id, e.target.value)} />
                                {err && <span className="muted" role="alert">{err}</span>}
                              </td>
                            );
                          })}
                          <td><Button variant="ghost" aria-label={`Remove item ${i + 1}`} disabled={rows.length === 1} onClick={() => setRows(rows.filter((_, k) => k !== i))}>Remove</Button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="toolbar">
                    <Button variant="secondary" disabled={rows.length >= MAX_ITEMS} onClick={() => setRows([...rows, { ...rows[rows.length - 1] }])}>Add item</Button>
                    <span className="muted">{rows.length} of {MAX_ITEMS} items</span>
                  </div>
                  <label className="field">
                    <span>Or paste a table (first line: parameter ids)</span>
                    <textarea className="input mono" rows={4} aria-describedby="paste-columns" value={paste} onChange={(e) => setPaste(e.target.value)} />
                  </label>
                  <p id="paste-columns" className="muted">The first line can name these columns: <span className="mono">{wf.parameters.map((p) => p.id).join(", ")}</span></p>
                  <Button variant="secondary" disabled={!paste.trim()} onClick={applyPaste}>Use pasted table</Button>
                  <label className="field"><span>Document name prefix (optional)</span><input className="input mono" value={prefix} maxLength={70} onChange={(e) => setPrefix(e.target.value)} /></label>
                  <label className="field"><span>Start at (optional, within 30 days)</span><input className="input" type="datetime-local" value={runAt} onChange={(e) => setRunAt(e.target.value)} /></label>
                  <label className="radio"><input type="checkbox" checked={stopFirst} onChange={(e) => setStopFirst(e.target.checked)} /> Stop after the first failed item</label>
                  {error && <div role="alert" className="note note--danger"><p>{error}</p></div>}
                  {asked && !checked.ok && !error && <div role="alert" className="note note--danger"><p>Fix the marked values first.</p></div>}
                  <div className="toolbar">
                    <Button variant="primary" disabled={busy || !canRunWorkflow(role)} onClick={() => void submit()}>Create batch</Button>
                  </div>
                  <p className="muted">Creating a batch runs nothing. A reviewer, admin or owner confirms it next.</p>
                </>
              )}
            </div>
          )
        }
      </Async>
    </Page>
  );
}

export function BatchPage() {
  const { projectId = "", batchId = "" } = useParams();
  const project = useProject(projectId);
  const [batch, setBatch] = useState<BatchView | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const toast = useToast();
  const role = project.data?.role ?? null;

  // The version the batch was made from, so its names and units are the right ones.
  const wf = useLoad(() => (batch ? automationApi.workflow(projectId, batch.workflow_id, batch.workflow_version) : Promise.resolve(null)), `batch-workflow:${batch?.workflow_id}:${batch?.workflow_version}`);

  const load = useMemo(() => async () => {
    try {
      setBatch(await automationApi.batch(projectId, batchId));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "INTERNAL_ERROR", "Something went wrong. Retry in a moment."));
    }
  }, [projectId, batchId]);
  useEffect(() => void load(), [load]);
  // Poll while the batch is confirmed and unfinished; this restarts when a confirmation moves it from waiting to queued.
  const status = batch?.status;
  useEffect(() => {
    if (!status || !batchLive(status)) return;
    const t = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(t);
  }, [status, load]);

  const confirm = async () => {
    if (!batch || !batch.items) return;
    setBusy(true);
    setProblem(null);
    try {
      setBatch(await automationApi.confirmBatch(projectId, batchId, batch.batch_hash, batch.items.length));
      setConfirming(false);
      setTyped("");
      toast.show("Confirmed");
    } catch (e) {
      setProblem(message(e));
    } finally {
      setBusy(false);
    }
  };
  const cancel = async () => {
    setBusy(true);
    try {
      setBatch(await automationApi.cancelBatch(projectId, batchId));
      toast.show("Cancelled");
    } catch (e) {
      toast.show(message(e));
      void load();
    } finally {
      setBusy(false);
    }
  };
  const total = batch?.items?.length ?? 0;
  return (
    <Page title={batch ? batchName(wf.data?.name, batch.created_at) : "Batch"} back={{ to: `/projects/${projectId}/batches`, label: "Batches" }} wide>
      {error && <ErrorNote error={error} />}
      {batch && (
        <>
          <p><Chip tone={BATCH_TONE[batch.status]} data-testid="batch-status">{BATCH_LABEL[batch.status]}</Chip> <span className="muted">Batch from {formatWhen(batch.created_at)}</span></p>
          <p className="muted" role="status" data-testid="batch-progress">{progressLine(batch)}{batch.run_at && batch.status === "queued" ? ` · starts ${formatWhen(batch.run_at)}` : ""}</p>
          <ul className="facts">
            <li><Chip tone="warning">High risk</Chip> A batch needs a confirmation of its item count.</li>
            <li>{batch.stop_on_first_failure ? "Stops after the first failed item." : "Continues after a failed item."} Items run one after another.</li>
            <li>Some values may be defaults of the workflow. This page cannot always tell which values were left blank.</li>
            <li>{NOT_CERTIFIED}</li>
          </ul>
          <Details><p className="mono muted">{batch.id}</p></Details>
          <div className="toolbar">
            {batch.status === "awaiting_confirmation" && canConfirmBatch(role) && <Button variant="primary" onClick={() => setConfirming(true)}>Confirm batch</Button>}
            {batch.status === "awaiting_confirmation" && !canConfirmBatch(role) && <span className="muted">A reviewer, admin or owner confirms this batch. Engineers cannot.</span>}
            {batchOpen(batch.status) && canRunWorkflow(role) && <Button variant="secondary" disabled={busy} onClick={() => void cancel()}>Cancel batch</Button>}
          </div>
          <table className="table table--stack" aria-label="Batch items">
            <thead><tr><th scope="col">#</th><th scope="col">Document</th><th scope="col">Status</th><th scope="col">Values</th><th scope="col">Result</th></tr></thead>
            <tbody>
              {(batch.items ?? []).map((it) => (
                <tr key={it.index}>
                  <th scope="row">{it.index + 1}</th>
                  <td data-label="Document">{it.status === "completed" ? <Link className="mono" to={`/projects/${projectId}/documents/${it.document}`}>{it.document}</Link> : <span className="mono">{it.document}</span>}</td>
                  <td data-label="Status"><Chip tone={ITEM_TONE[it.status]}>{ITEM_LABEL[it.status]}</Chip></td>
                  <td data-label="Values">{valueLine(it.values, wf.data?.parameters ?? [])}</td>
                  <td data-label="Result">{it.error ? <span role="note">{it.error.message}</span> : it.validation_status ? resultText(it.validation_status) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Dialog
            open={confirming}
            onClose={() => setConfirming(false)}
            title={`Confirm ${total} documents?`}
            description={`This runs the workflow ${total} times and creates ${total} new documents. Type ${total} to confirm.`}
            actions={<><Button variant="secondary" onClick={() => setConfirming(false)}>Keep waiting</Button><Button variant="primary" disabled={busy || !countMatches(typed, total)} onClick={() => void confirm()}>Confirm and run</Button></>}
          >
            <label className="field"><span>Number of items</span><input className="input mono" inputMode="numeric" value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus /></label>
            {problem && <p role="alert" className="muted">{problem}</p>}
          </Dialog>
        </>
      )}
    </Page>
  );
}
