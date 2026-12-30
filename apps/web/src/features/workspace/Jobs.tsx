import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Details } from "../../components/ui/Details";
import { Dialog } from "../../components/ui/Dialog";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type JobRow } from "../../services/admin-api";
import type { JobEvent } from "../../services/chat-api";
import { followJob } from "../../services/job-stream";
import { processLeftText } from "../../services/process-left";
import { conversationLink, eventText, fromChat, jobName, type NamedRequest } from "./job-names";
import { JOB_LABEL, JOB_TONE, can, formatClock, formatDuration, formatWhen, isActive } from "./model";
import { ProjectNav, useProject } from "./Projects";
import { Async, Empty, Page, useLoad } from "./ui";

const POLL_MS = 3000;
/** The server reads at most this many jobs of a project and does not say when there are more (F13-LIST-500). */
const SERVER_LIST_LIMIT = 500;

function CancelButton({ projectId, job, name, onDone }: { projectId: string; job: JobRow; name: string; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const go = async () => {
    setBusy(true);
    try {
      await adminApi.cancelJob(projectId, job.id);
      toast.show("Cancelled");
      setOpen(false);
      onDone();
    } catch (e) {
      toast.show(e instanceof ApiError ? e.message : "The job could not be cancelled. Retry in a moment.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)} aria-label={`Cancel job: ${name}`}>Cancel</Button>
      <Dialog open={open} onClose={() => setOpen(false)} title="Cancel this job?" description="The running CAD step is stopped. Work already saved as a revision stays.">
        <div className="ui-dialog__actions">
          <Button variant="secondary" onClick={() => setOpen(false)}>Keep running</Button>
          <Button variant="danger" disabled={busy} onClick={() => void go()}>Cancel job</Button>
        </div>
      </Dialog>
    </>
  );
}

export function JobsPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  // The requests only give the names: they are read again only for a job that is new, and the jobs are shown without them too.
  const requests = useRef<{ projectId: string; asked: Set<string>; byId: Map<string, NamedRequest>; failed: boolean }>({ projectId: "", asked: new Set(), byId: new Map(), failed: false });
  const jobs = useLoad(async () => {
    if (requests.current.projectId !== projectId) requests.current = { projectId, asked: new Set(), byId: new Map(), failed: false };
    const names = requests.current;
    const rows = await adminApi.jobs(projectId);
    const wanted = rows.flatMap((j) => (j.request_id && !names.asked.has(j.request_id) ? [j.request_id] : []));
    if (wanted.length > 0) {
      try {
        for (const r of await adminApi.requests(projectId)) names.byId.set(r.id, r);
        for (const id of wanted) names.asked.add(id);
        names.failed = false;
      } catch {
        names.failed = true;
      }
    }
    return rows;
  }, `jobs:${projectId}`);
  const requestOf = (j: JobRow) => (j.request_id ? requests.current.byId.get(j.request_id) : undefined);
  const active = jobs.data?.some((j) => isActive(j.status)) ?? false;
  const reload = jobs.reload;
  useEffect(() => {
    if (!active) return;
    const t = setInterval(reload, POLL_MS);
    return () => clearInterval(t);
  }, [active, reload]);
  const role = project.data?.role ?? null;
  return (
    <Page title="Jobs" back={{ to: `/projects/${projectId}`, label: project.data?.name ?? "Project" }}>
      <ProjectNav projectId={projectId} role={role} />
      <Async state={jobs}>
        {(all) => {
          const rows = [...all].sort((a, b) => b.created_at.localeCompare(a.created_at));
          return rows.length === 0 ? (
            <Empty>No jobs yet. A job starts when you send a request in a chat.</Empty>
          ) : (
            <>
              <p className="muted" role="status">{active ? "Updating every few seconds while a job is active." : "No job is active."}</p>
              {requests.current.failed && <p className="muted">The texts of the requests could not be read, so jobs are named by their time.</p>}
              {rows.length >= SERVER_LIST_LIMIT && <p className="note" role="note">The server lists at most {SERVER_LIST_LIMIT} jobs of a project. This project may have more; they are not shown here.</p>}
              <table className="table table--stack" aria-label="Jobs">
                <thead><tr><th scope="col">Job</th><th scope="col">Status</th><th scope="col">Created</th><th scope="col">Duration</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {rows.map((j) => {
                    const name = jobName(j, requestOf(j));
                    const chat = conversationLink(projectId, requestOf(j));
                    return (
                      <tr key={j.id}>
                        <th scope="row"><Link to={`/projects/${projectId}/jobs/${j.id}`}>{name}</Link></th>
                        <td><Chip tone={JOB_TONE[j.status]}>{JOB_LABEL[j.status]}</Chip></td>
                        <td data-label="Created">{formatWhen(j.created_at)}</td>
                        <td data-label="Duration">{formatDuration(j.started_at, j.finished_at)}</td>
                        <td className="actions">
                          {chat && <Link className="ui-button ui-button--ghost" to={chat} aria-label={`Open conversation: ${name}`}>Open conversation</Link>}
                          {isActive(j.status) && can(role, "cancel_job") && <CancelButton projectId={projectId} job={j} name={name} onDone={jobs.reload} />}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <Details>
                <ul className="facts muted">{rows.map((j) => <li key={j.id}>{jobName(j, requestOf(j))}, {formatWhen(j.created_at)}: job {j.id}{j.request_id ? `, request ${j.request_id}` : ""}</li>)}</ul>
              </Details>
            </>
          );
        }}
      </Async>
    </Page>
  );
}

export const eventLine = (e: JobEvent): string => {
  const p = e.payload;
  const detail = e.type === "progress" ? String(p.node ?? p.phase ?? "") : e.type === "failed" ? String((p.error as { message?: string } | undefined)?.message ?? "") : e.type === "cancelled" ? (processLeftText(p) ?? String(p.reason ?? "")) : "";
  const left = p.process_left === true ? ` (process ${String(p.process_id)})` : "";
  return `${String(e.sequence).padStart(3, "0")} ${e.timestamp} ${e.type}${detail ? ` ${detail}` : ""}${left}`;
};

export function JobPage() {
  const { projectId = "", jobId = "" } = useParams();
  const project = useProject(projectId);
  const job = useLoad(() => adminApi.job(projectId, jobId), `job:${jobId}`);
  const requestId = job.data?.request_id ?? null;
  const asked = useLoad(async () => (requestId ? adminApi.request(projectId, requestId) : null), `job-request:${projectId}:${requestId ?? ""}`);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [live, setLive] = useState<"live" | "reconnecting" | "closed">("closed");
  const toast = useToast();
  const last = useRef(0);
  const reload = job.reload;

  useEffect(() => {
    let closed = false;
    let stop = () => {};
    setEvents([]);
    last.current = 0;
    void adminApi.jobEvents(projectId, jobId, 0).then((first) => {
      if (closed) return;
      setEvents(first);
      last.current = first.at(-1)?.sequence ?? 0;
      const done = first.some((e) => ["completed", "failed", "cancelled"].includes(e.type));
      if (done) return;
      const stream = followJob({
        projectId, jobId, after: last.current,
        onEvent: (e) => { last.current = e.sequence; setEvents((all) => [...all, e]); if (["completed", "failed", "cancelled"].includes(e.type)) reload(); },
        onState: setLive,
      });
      stop = stream.close;
    }, () => {});
    return () => { closed = true; stop(); };
  }, [projectId, jobId, reload]);

  const role = project.data?.role ?? null;
  const copy = async () => {
    await navigator.clipboard?.writeText(events.map(eventLine).join("\n"));
    toast.show("Copied log");
  };
  const left = events.map((e) => (e.type === "cancelled" && processLeftText(e.payload) ? `${processLeftText(e.payload)} (process ${String(e.payload.process_id)})` : null)).find(Boolean);
  const answered = !asked.loading; // before that the name would jump
  const name = job.data && (answered || !requestId) ? jobName(job.data, asked.data) : "Job";
  const chat = conversationLink(projectId, asked.data);
  const full = asked.data?.text.trim() ?? "";
  const drawing = job.data?.kind === "drawing_build" && typeof job.data.result?.document === "string" ? job.data.result.document : null;
  return (
    <Page title={name} back={{ to: `/projects/${projectId}/jobs`, label: "Jobs" }}>
      <Async state={job}>
        {(j) => (
          <>
            <p><Chip tone={JOB_TONE[j.status]} data-testid="job-status">{JOB_LABEL[j.status]}</Chip></p>
            {full && full !== name && <p className="job__text">{full}</p>}
            {requestId && answered && !full && <p className="muted">The text of this request is not available.</p>}
            {!requestId && !fromChat(j) && <p className="muted">This job did not start in a chat.</p>}
            {drawing && <p>Drawing: <Link to={`/projects/${projectId}/documents/${encodeURIComponent(drawing)}`} className="mono job__link">{drawing}</Link></p>}
            <ul className="facts">
              <li>Created {formatWhen(j.created_at)}</li>
              <li>Duration {formatDuration(j.started_at, j.finished_at)}</li>
              {j.error && <li role="alert">{j.error.message}</li>}
              {left && <li role="alert">{left}</li>}
              {isActive(j.status) && <li>{live === "reconnecting" ? "Reconnecting to the live stream." : "Following live events."}</li>}
            </ul>
            <div className="toolbar">
              {chat && <Link className="ui-button ui-button--secondary" to={chat}>Open conversation</Link>}
              {isActive(j.status) && can(role, "cancel_job") && <CancelButton projectId={projectId} job={j} name={name} onDone={reload} />}
              <Button variant="secondary" onClick={() => void copy()} disabled={events.length === 0}>Copy log</Button>
            </div>
          </>
        )}
      </Async>
      <h2 className="section">Steps</h2>
      <div role="log" aria-label="Job log" className="job__steps" tabIndex={0} data-testid="job-log">
        {events.length === 0 ? <span className="muted">No events yet.</span> : (
          <ol>{events.map((e) => <li key={e.sequence} data-type={e.type}><span>{eventText(e)}</span> <time dateTime={e.timestamp} className="muted">{formatClock(e.timestamp)}</time></li>)}</ol>
        )}
      </div>
      {job.data && (
        <Details>
          <p className="muted mono">Job {jobId}{requestId ? `, request ${requestId}` : ""}</p>
          {job.data.error && <p className="muted mono">Error code {job.data.error.code}</p>}
          {events.length > 0 && <pre className="log mono" tabIndex={0} aria-label="Raw log">{events.map((e) => <div key={e.sequence}>{eventLine(e)}</div>)}</pre>}
        </Details>
      )}
    </Page>
  );
}

