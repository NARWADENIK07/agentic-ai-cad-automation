import { useEffect } from "react";
import { Link } from "react-router-dom";
import { Chip } from "../../components/ui/Chip";
import { adminApi, type DocumentRow, type JobRow, type ProjectRow } from "../../services/admin-api";
import { useAuth } from "../../stores/auth";
import { formatWhen } from "./model";
import { jobName } from "./job-names";
import { JOB_LABEL, JOB_TONE } from "./model";
import { Async, Empty, Page, useLoad } from "./ui";

interface Overview {
  projects: ProjectRow[];
  documents: (DocumentRow & { projectId: string; project: string })[];
  jobs: (JobRow & { projectId: string; project: string; name: string })[];
}

const LOOK_AT = 5; // projects whose documents and jobs the dashboard reads

/** Newest projects first; one failed project does not hide the others. The jobs are read first: a job that is done then has its document in the list (F18-DASHBOARD-RACE). */
async function overview(): Promise<Overview> {
  const projects = (await adminApi.projects()).sort((a, b) => b.created_at.localeCompare(a.created_at));
  const parts = await Promise.allSettled(
    projects.slice(0, LOOK_AT).map(async (p) => {
      const jobs = await adminApi.jobs(p.id);
      const [docs, requests] = await Promise.all([adminApi.documents(p.id), adminApi.requests(p.id).catch(() => [])]);
      const byId = new Map(requests.map((r) => [r.id, r]));
      return { docs: docs.map((d) => ({ ...d, projectId: p.id, project: p.name })), jobs: jobs.map((j) => ({ ...j, projectId: p.id, project: p.name, name: jobName(j, j.request_id ? byId.get(j.request_id) : null) })) };
    }),
  );
  const ok = parts.flatMap((r) => (r.status === "fulfilled" ? [r.value] : []));
  return {
    projects,
    documents: ok.flatMap((o) => o.docs).sort((a, b) => b.created_at.localeCompare(a.created_at)),
    jobs: ok.flatMap((o) => o.jobs).sort((a, b) => b.created_at.localeCompare(a.created_at)),
  };
}

export function Dashboard() {
  const profile = useAuth((s) => s.profile);
  const data = useLoad(overview, "overview");
  const health = useLoad(() => adminApi.health(), "dash-health");
  useEffect(() => { document.title = "Dashboard · CAD Studio"; }, []);
  return (
    <Page
      title={profile?.display_name ? `Welcome back, ${profile.display_name}` : "Dashboard"}
      actions={
        <span role="status" data-testid="health">
          {health.data ? <Chip tone={health.data.status === "ok" ? "success" : "danger"}>{health.data.status === "ok" ? "System ready" : "System needs attention"}</Chip> : health.error ? <Chip tone="danger">System not reachable</Chip> : <Chip>Checking system</Chip>}
        </span>
      }
      wide
    >
      <Async state={data} rows={4}>
        {(o) =>
          o.projects.length === 0 ? (
            <Empty action={<Link to="/projects" className="ui-button ui-button--primary">Create a project</Link>}>No projects yet. Create a project, then describe a part to create the first document.</Empty>
          ) : (
            <>
            {o.projects.length > LOOK_AT && <p className="muted">Documents and jobs are shown for the {LOOK_AT} newest of {o.projects.length} projects.</p>}
            <div className="grid">
              <section aria-labelledby="d-projects">
                <h2 id="d-projects" className="section">Recent projects</h2>
                <ul className="plain-list">{o.projects.slice(0, 5).map((p) => <li key={p.id}><Link to={`/projects/${p.id}`}>{p.name}</Link> <span className="muted">{formatWhen(p.created_at)}</span></li>)}</ul>
              </section>
              <section aria-labelledby="d-docs">
                <h2 id="d-docs" className="section">Recent documents</h2>
                {o.documents.length === 0 ? <p className="muted">No documents yet.</p> : (
                  <ul className="plain-list">{o.documents.slice(0, 5).map((d) => <li key={d.id}><Link to={`/projects/${d.projectId}/documents/${encodeURIComponent(d.name)}`} className="mono">{d.name}</Link> <span className="muted">in {d.project} · {d.revision_count} revision{d.revision_count === 1 ? "" : "s"}</span></li>)}</ul>
                )}
              </section>
              <section aria-labelledby="d-jobs">
                <h2 id="d-jobs" className="section">Recent jobs</h2>
                {o.jobs.length === 0 ? <p className="muted">No jobs yet.</p> : (
                  <ul className="plain-list">{o.jobs.slice(0, 6).map((j) => <li key={j.id}><Link to={`/projects/${j.projectId}/jobs/${j.id}`} >{j.name}</Link> <Chip tone={JOB_TONE[j.status]}>{JOB_LABEL[j.status]}</Chip> <span className="muted">in {j.project} · {formatWhen(j.created_at)}</span></li>)}</ul>
                )}
              </section>
            </div>
            </>
          )
        }
      </Async>
    </Page>
  );
}
