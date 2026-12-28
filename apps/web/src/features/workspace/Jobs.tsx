import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Dialog } from "../../components/ui/Dialog";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type JobRow } from "../../services/admin-api";
import type { JobEvent } from "../../services/chat-api";
import { followJob } from "../../services/job-stream";
import { processLeftText } from "../../services/process-left";
import { JOB_LABEL, JOB_TONE, can, formatDuration, formatWhen, isActive } from "./model";
import { ProjectNav, useProject } from "./Projects";
import { Async, Empty, Page, useLoad } from "./ui";

const POLL_MS = 3000;

function CancelButton({ projectId, job, onDone }: { projectId: string; job: JobRow; onDone: () => void }) {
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
      <Button variant="secondary" onClick={() => setOpen(true)} aria-label={`Cancel job ${job.id}`}>Cancel</Button>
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
  const jobs = useLoad(() => adminApi.jobs(projectId), `jobs:${projectId}`);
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
        {(rows) =>
          rows.length === 0 ? (
            <Empty>No jobs yet. A job starts when you send a request in a chat.</Empty>
          ) : (
            <>
              <p className="muted" role="status">{active ? "Updating every few seconds while a job is active." : "No job is active."}</p>
              <table className="table" aria-label="Jobs">
                <thead><tr><th scope="col">Job</th><th scope="col">Status</th><th scope="col">Created</th><th scope="col">Duration</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {[...rows].sort((a, b) => b.created_at.localeCompare(a.created_at)).map((j) => (
                    <tr key={j.id}>
                      <th scope="row"><Link to={`/projects/${projectId}/jobs/${j.id}`} className="mono">{j.id}</Link></th>
                      <td><Chip tone={JOB_TONE[j.status]}>{JOB_LABEL[j.status]}</Chip></td>
                      <td>{formatWhen(j.created_at)}</td>
                      <td>{formatDuration(j.started_at, j.finished_at)}</td>
                      <td className="actions">{isActive(j.status) && can(role, "cancel_job") && <CancelButton projectId={projectId} job={j} onDone={jobs.reload} />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )
        }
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
  const left = events.map((e) => (e.type === "cancelled" ? processLeftText(e.payload) : null)).find(Boolean);
  return (
    <Page title="Job" back={{ to: `/projects/${projectId}/jobs`, label: "Jobs" }}>
      <Async state={job}>
        {(j) => (
          <>
            <p><span className="mono">{j.id}</span> <Chip tone={JOB_TONE[j.status]} data-testid="job-status">{JOB_LABEL[j.status]}</Chip></p>
            <ul className="facts">
              <li>Created {formatWhen(j.created_at)}</li>
              <li>Duration {formatDuration(j.started_at, j.finished_at)}</li>
              {j.error && <li role="alert">{j.error.message}</li>}
              {left && <li role="alert">{left}</li>}
              {isActive(j.status) && <li>{live === "reconnecting" ? "Reconnecting to the live stream." : "Following live events."}</li>}
            </ul>
            <div className="toolbar">
              {isActive(j.status) && can(role, "cancel_job") && <CancelButton projectId={projectId} job={j} onDone={reload} />}
              <Button variant="secondary" onClick={() => void copy()} disabled={events.length === 0}>Copy log</Button>
            </div>
          </>
        )}
      </Async>
      <h2 className="section">Log</h2>
      <div role="log" aria-label="Job log" className="log mono" tabIndex={0} data-testid="job-log">
        {events.length === 0 ? <span className="muted">No events yet.</span> : events.map((e) => <div key={e.sequence}>{eventLine(e)}</div>)}
      </div>
    </Page>
  );
}

