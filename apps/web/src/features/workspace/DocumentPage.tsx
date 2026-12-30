import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Card } from "../../components/ui/Card";
import { Details } from "../../components/ui/Details";
import { Dialog } from "../../components/ui/Dialog";
import { useToast } from "../../components/ui/Toast";
import { CheckIcon, CrossIcon, DashIcon, WarnIcon } from "../../components/ui/icons";
import { ApiError, requestBytes } from "../../services/api";
import { saveBytes } from "../../services/save-bytes";
import { adminApi, type Diff, type Rev } from "../../services/admin-api";
import { ConversionPanel } from "../conversion/ConversionPanel";
import { DrawingSheet } from "../drawings/DrawingSheet";
import { ImpactReportView } from "../changes/ImpactReport";
import { checkLabel } from "../chat/model";
import { STATUS_LABEL } from "../changes/model";
import { formatSize, revisionTag } from "../artifacts/model";
import { KIND_LABEL, can, formatWhen, showValue, summarizeDiff } from "./model";
import { usePeople, type People } from "./people";
import { useProject } from "./Projects";
import { Async, Empty, ErrorNote, Page, useLoad } from "./ui";

const STATUS = {
  pass: ["Pass", <CheckIcon key="p" />],
  fail: ["Fail", <CrossIcon key="f" />],
  warn: ["Warning", <WarnIcon key="w" />],
  unmeasured: ["Not measured", <DashIcon key="u" />],
} as const;

function Status({ value }: { value: string | null | undefined }) {
  const hit = value ? STATUS[value as keyof typeof STATUS] : undefined;
  return hit ? <span className="status">{hit[1]}{hit[0]}</span> : <span className="muted">{value && value !== "none" ? value : "Not validated"}</span>;
}

async function save(url: string, name: string) {
  const { bytes } = await requestBytes(url);
  saveBytes(bytes, name);
}

function RollbackDialog({ projectId, doc, target, onClose, onDone }: { projectId: string; doc: string; target: Rev | null; onClose: () => void; onDone: () => void }) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();
  useEffect(() => { setTyped(""); setError(null); }, [target?.id]);
  if (!target) return null;
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      await adminApi.rollback(projectId, doc, target.id, typed, crypto.randomUUID());
      toast.show(`Rolled back to ${revisionTag(target.number)}`);
      onClose();
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The rollback failed. Retry in a moment.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onClose={onClose} title={`Roll back to ${revisionTag(target.number)}`}
      description={`This creates a new revision with the content of ${revisionTag(target.number)}. Older revisions stay in the history. Type the document name to confirm.`}>
      <label className="field">
        <span>Document name</span>
        <input className="input mono" value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus autoComplete="off" placeholder={doc} />
      </label>
      {error && <p role="alert" className="note note--danger">{error}</p>}
      <div className="ui-dialog__actions">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button variant="danger" disabled={busy || typed !== doc} onClick={() => void go()}>Roll back</Button>
      </div>
    </Dialog>
  );
}

/** The change request that made a revision, with the impact report that was approved (F21). */
function ChangeDialog({ projectId, changeId, people, onClose }: { projectId: string; changeId: string | null; people: People; onClose: () => void }) {
  const change = useLoad(() => (changeId ? adminApi.change(projectId, changeId) : Promise.resolve(null)), `change:${projectId}:${changeId}`);
  if (!changeId) return null;
  const c = change.data;
  return (
    <Dialog open onClose={onClose} title="Change request" description={c ? `${STATUS_LABEL[c.status] ?? c.status}. Created by ${people.name(c.created_by)}${c.decided_by ? `, decided by ${people.name(c.decided_by)} on ${formatWhen(c.decided_at)}` : ""}.` : "Loading the impact report."}>
      {change.error ? <ErrorNote error={change.error} onRetry={change.reload} /> : c?.report ? <ImpactReportView report={c.report} /> : <p className="muted">{c ? "This change request has no report." : "Loading…"}</p>}
      {c && <Details><p className="muted mono">Change {c.id}, created by {c.created_by}{c.decided_by ? `, decided by ${c.decided_by}` : ""}</p></Details>}
      <div className="ui-dialog__actions"><Button variant="secondary" onClick={onClose}>Close</Button></div>
    </Dialog>
  );
}

/** One side of a check: the measured value and the result in words. */
function Side({ side, unit }: { side: Diff["checks"][number]["from"]; unit: string | null }) {
  if (!side) return <span className="muted">Not in this revision</span>;
  const missing = side.measured === null || side.measured === undefined;
  return (
    <span className="check-side">
      {!(missing && side.status === "unmeasured") && <span className="mono">{showValue(side.measured, unit)}</span>}
      {side.status && <Status value={side.status} />}
    </span>
  );
}

export function DiffView({ diff }: { diff: Diff }) {
  const s = summarizeDiff(diff);
  return (
    <section aria-label="Comparison" className="diff" data-testid="diff">
      <p><strong>{revisionTag(diff.from.number)}</strong> → <strong>{revisionTag(diff.to.number)}</strong>. {s.line}</p>
      <ul className="facts">
        <li>File size {formatSize(diff.metadata.size_bytes.from)} → {formatSize(diff.metadata.size_bytes.to)}</li>
        <li>Check result: <Status value={diff.metadata.validation_status.from} /> → <Status value={diff.metadata.validation_status.to} /></li>
        {diff.metadata.operations_added.length > 0 && <li>Operations added: {diff.metadata.operations_added.length}</li>}
        {diff.metadata.operations_removed.length > 0 && <li>Operations removed: {diff.metadata.operations_removed.length}</li>}
      </ul>
      {diff.parameters === "not_recorded" && <p className="muted">Parameter values are not recorded per revision, so this comparison covers validation checks and file facts only.</p>}
      {diff.checks.length === 0 ? (
        <p className="muted">Neither revision has a stored validation report.</p>
      ) : (
        <table className="table table--stack" aria-label="Check differences">
          <thead><tr><th scope="col">Check</th><th scope="col">{revisionTag(diff.from.number)}</th><th scope="col">{revisionTag(diff.to.number)}</th><th scope="col">Changed</th></tr></thead>
          <tbody>
            {diff.checks.map((c) => (
              <tr key={c.id} data-changed={c.changed}>
                <th scope="row">{checkLabel(c.id)}</th>
                <td data-label={revisionTag(diff.from.number)}><Side side={c.from} unit={c.unit} /></td>
                <td data-label={revisionTag(diff.to.number)}><Side side={c.to} unit={c.unit} /></td>
                <td>{c.changed ? <Chip tone="warning">Changed</Chip> : <span className="muted">Same</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {(diff.checks.length > 0 || diff.metadata.operations_added.length + diff.metadata.operations_removed.length > 0) && (
        <Details>
          <ul className="facts muted">
            {diff.checks.map((c) => <li key={c.id}>{checkLabel(c.id)}: check {c.id}</li>)}
            {diff.metadata.operations_added.length > 0 && <li>Operations added: {diff.metadata.operations_added.join(", ")}</li>}
            {diff.metadata.operations_removed.length > 0 && <li>Operations removed: {diff.metadata.operations_removed.join(", ")}</li>}
          </ul>
        </Details>
      )}
    </section>
  );
}

export function DocumentPage() {
  const { projectId = "", name = "" } = useParams();
  const project = useProject(projectId);
  const people = usePeople();
  const doc = useLoad(() => adminApi.document(projectId, name), `doc:${projectId}:${name}`);
  const revs = useLoad(() => adminApi.revisions(projectId, name), `revs:${projectId}:${name}`);
  const isDrawing = doc.data?.document_type === "drawing";
  const inspect = useLoad(() => (isDrawing ? Promise.resolve(null) : adminApi.inspect(projectId, name)), `inspect:${projectId}:${name}:${isDrawing}:${doc.data?.head_revision_id ?? ""}`);
  const siblings = useLoad(() => adminApi.documents(projectId), `siblings:${projectId}:${name}`);
  const drawings = (siblings.data ?? []).filter((d) => d.source_document === name);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [rollback, setRollback] = useState<Rev | null>(null);
  const [shownChange, setShownChange] = useState<string | null>(null);
  const toast = useToast();
  const role = project.data?.role ?? null;
  const head = doc.data?.head_revision_id ?? null;
  const rows = revs.data ? [...revs.data].sort((a, b) => b.number - a.number) : [];
  const current = rows.find((r) => r.id === head) ?? rows[0]; // the newest one until the document has answered; a new revision always becomes the current one

  // Compare the previous revision with the head by default.
  useEffect(() => {
    if (rows.length >= 2 && !from && !to) {
      setFrom(rows[1]!.id);
      setTo(rows[0]!.id);
    }
  }, [rows.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const diff = useLoad(() => (from && to ? adminApi.diff(projectId, name, from, to) : Promise.resolve(null)), `diff:${from}:${to}`);

  const download = async (r: Rev) => {
    const file = `${name}_${revisionTag(r.number)}.FCStd`;
    try {
      await save(adminApi.downloadUrl(projectId, name, r.id), file);
      toast.show(`Downloaded ${file}`);
    } catch (e) {
      toast.show(e instanceof ApiError ? e.message : "The download failed. Retry in a moment.");
    }
  };
  const refresh = () => { doc.reload(); revs.reload(); };
  const option = (r: Rev) => <option key={r.id} value={r.id}>{revisionTag(r.number)}{r.id === head ? " (current)" : ""}</option>;

  return (
    <Page title={name} back={{ to: `/projects/${projectId}`, label: project.data?.name ?? "Project" }} wide
      actions={can(role, isDrawing ? "edit_drawing" : "create_drawing") && doc.data && head ? <Link className="ui-button ui-button--secondary" to={`/projects/${projectId}/documents/${encodeURIComponent(name)}/drawing/${isDrawing ? "edit" : "new"}`}>{isDrawing ? "Edit drawing" : "Create drawing"}</Link> : undefined}>
      {isDrawing && revs.data && <DrawingSheet projectId={projectId} name={name} revisions={rows} head={head} />}
      {drawings.length > 0 && (
        <section aria-labelledby="part-drawings">
          <h2 id="part-drawings" className="section">Drawings of this part</h2>
          <ul className="plain-list">
            {drawings.map((d) => <li key={d.id}><Link to={`/projects/${projectId}/documents/${encodeURIComponent(d.name)}`} className="mono">{d.name}</Link></li>)}
          </ul>
        </section>
      )}
      <Async state={revs}>
        {() =>
          rows.length === 0 ? (
            <Empty>This document has no revisions yet.</Empty>
          ) : (
            <>
              {current && (
                <section aria-labelledby="current-revision">
                  <Card className="current-revision">
                    <h2 id="current-revision" className="section">Current revision</h2>
                    <p className="current-revision__line"><Chip className="mono" tone="selected">{revisionTag(current.number)}</Chip> <Status value={current.validation_status} /></p>
                    <p className="muted">{KIND_LABEL[current.kind] ?? current.kind} on {formatWhen(current.created_at)} by {people.name(current.actor)}</p>
                    <p>{isDrawing ? "This does not certify the drawing or the design." : "Geometric checks only. This does not certify the design."}</p>
                    <div><Button variant="primary" onClick={() => void download(current)} aria-label="Download the current revision">Download FreeCAD file</Button></div>
                  </Card>
                </section>
              )}

              {doc.data && !isDrawing && <ConversionPanel projectId={projectId} doc={name} inspect={inspect.data} onSave={(url, file) => save(url, file)} />}

              <h2 className="section">Revisions</h2>
              <p className="muted">Revisions are read-only. The current revision is the latest saved state; {isDrawing ? "each change to the drawing makes a new one" : "promotion to a new revision happens when you approve a change in a chat"}.</p>
              <table className="table table--stack" aria-label="Revisions">
                <thead><tr><th scope="col">Revision</th><th scope="col">How it was made</th><th scope="col">Check result</th><th scope="col">Size</th><th scope="col">By</th><th scope="col">When</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} data-testid={`rev-${r.number}`}>
                      <th scope="row"><Chip className="mono" tone={r.id === head ? "selected" : "neutral"}>{revisionTag(r.number)}</Chip> {r.id === head && <span className="muted">Current</span>}</th>
                      <td>{KIND_LABEL[r.kind] ?? r.kind}{r.change_request_id && <> <Chip tone="neutral">Parameter change</Chip></>}</td>
                      <td><Status value={r.validation_status} /></td>
                      <td data-label="Size">{formatSize(r.size_bytes)}</td>
                      <td data-label="By">{people.name(r.actor)}</td>
                      <td data-label="When">{formatWhen(r.created_at)}</td>
                      <td className="actions">
                        {r.change_request_id && <Button variant="ghost" onClick={() => setShownChange(r.change_request_id!)} aria-label={`Impact report of ${revisionTag(r.number)}`}>Impact report</Button>}
                        <Button variant="ghost" onClick={() => void download(r)} aria-label={`Download ${revisionTag(r.number)}`}>Download</Button>
                        {can(role, "rollback") && r.id !== head && <Button variant="ghost" onClick={() => setRollback(r)} aria-label={`Roll back to ${revisionTag(r.number)}`}>Roll back</Button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Details>
                <ul className="facts muted">{rows.map((r) => <li key={r.id}>{revisionTag(r.number)}: revision {r.id}, by {r.actor}, SHA-256 {r.sha256}</li>)}</ul>
              </Details>

              <h2 className="section">Compare revisions</h2>
              {rows.length < 2 ? (
                <p className="muted">A second revision is needed to compare.</p>
              ) : (
                <div className="compare">
                  <label className="field field--inline"><span>From</span><select className="input" value={from} onChange={(e) => setFrom(e.target.value)}>{rows.map(option)}</select></label>
                  <label className="field field--inline"><span>To</span><select className="input" value={to} onChange={(e) => setTo(e.target.value)}>{rows.map(option)}</select></label>
                </div>
              )}
              {diff.error ? <ErrorNote error={diff.error} onRetry={diff.reload} /> : diff.data ? <DiffView diff={diff.data} /> : null}
            </>
          )
        }
      </Async>
      <ChangeDialog projectId={projectId} changeId={shownChange} people={people} onClose={() => setShownChange(null)} />
      <RollbackDialog projectId={projectId} doc={name} target={rollback} onClose={() => setRollback(null)} onDone={refresh} />
    </Page>
  );
}
