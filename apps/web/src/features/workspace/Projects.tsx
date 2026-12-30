import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, NavLink, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import { Dialog } from "../../components/ui/Dialog";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type DocumentRow, type JobRow, type ProjectRow } from "../../services/admin-api";
import { useProjects } from "../../stores/projects";
import { UploadedDrawings } from "../intake/UploadedDrawings";
import { GEOMETRY_ONLY_NOTE, IMPORT_ACCEPT, importFormatOf } from "../conversion/model";
import { JOB_LABEL, JOB_TONE, ROLE_LABEL, can, fileFromDesktop, formatWhen } from "./model";
import { Async, Empty, Page, useLoad } from "./ui";

export function useProject(projectId: string) {
  return useLoad(() => adminApi.project(projectId), `project:${projectId}`);
}

export function ProjectNav({ projectId, role }: { projectId: string; role: string | null }) {
  const base = `/projects/${projectId}`;
  return (
    <nav className="subnav" aria-label="Project sections">
      <NavLink to={base} end>Documents</NavLink>
      <NavLink to={`${base}/jobs`}>Jobs</NavLink>
      <NavLink to={`${base}/workflows`}>Workflows</NavLink>
      <NavLink to={`${base}/batches`}>Batches</NavLink>
      <NavLink to={`${base}/knowledge`}>Knowledge</NavLink>
      {can(role, "read_audit") && <NavLink to={`${base}/audit`}>Activity</NavLink>}
    </nav>
  );
}

function NewProject({ onDone }: { onDone: (p: ProjectRow) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();
  const create = useProjects((s) => s.create);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const row = await create(name);
      toast.show("Created project");
      setOpen(false);
      setName("");
      onDone(row);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The project was not created. Retry in a moment.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>New project</Button>
      <Dialog open={open} onClose={() => setOpen(false)} title="New project" description="A project holds documents, jobs and activity.">
        <form onSubmit={(e) => void submit(e)} className="form">
          <label className="field">
            <span>Project name</span>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required autoFocus />
          </label>
          {error && <p role="alert" className="note note--danger">{error}</p>}
          <div className="ui-dialog__actions">
            <Button variant="secondary" type="button" onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" type="submit" disabled={busy || !name.trim()}>Create project</Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}

export function ProjectsPage() {
  const state = useLoad(() => adminApi.projects(), "projects");
  const nav = useNavigate();
  const load = useProjects((s) => s.load);
  const importing = useSearchParams()[0].get("import") === "1"; // "Open a STEP file" without a project
  const roles = state.data?.map((p) => p.role) ?? [];
  const mayCreate = roles.length === 0 || roles.some((r) => can(r, "create_project"));
  return (
    <Page title="Projects" actions={mayCreate ? <NewProject onDone={(p) => { void load(); nav(`/projects/${p.id}${importing ? "?import=1" : ""}`); }} /> : null}>
      {importing && <p className="note" role="status">A STEP file is imported into a project. Create a project first; the import opens next. Or open a project and choose Import document.</p>}
      <Async state={state}>
        {(projects) =>
          projects.length === 0 ? (
            <Empty>No projects yet. Create a project to keep documents, jobs and activity together.</Empty>
          ) : (
            <ul className="cards" aria-label="Projects">
              {projects.map((p) => (
                <li key={p.id}>
                  <Card className="rowcard">
                    <Link to={`/projects/${p.id}`} className="rowcard__title">{p.name}</Link>
                    <p className="muted">{p.description || "No description."}</p>
                    <p className="muted">Created {formatWhen(p.created_at)} {p.role && <Chip>{ROLE_LABEL[p.role]}</Chip>}</p>
                  </Card>
                </li>
              ))}
            </ul>
          )
        }
      </Async>
    </Page>
  );
}

const safeName = (file: string) => file.replace(/\.[^.]*$/, "").replace(/[^A-Za-z0-9_-]/g, "_").replace(/^[^A-Za-z0-9]+/, "").slice(0, 80);

/** `openNow` opens the dialog once ("Open a STEP file" in the chat); `onOpened` then takes the wish out of the address. */
export function ImportDocument({ projectId, onDone, openNow = false, onOpened }: { projectId: string; onDone: () => void; openNow?: boolean; onOpened?: () => void }) {
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();
  useEffect(() => {
    if (!openNow) return;
    setOpen(true);
    onOpened?.();
  }, [openNow, onOpened]);
  // The desktop shell sends a natively chosen file as `desktop:file-chosen`; preventDefault tells it the event was taken.
  useEffect(() => {
    const onChosen = (e: Event) => {
      const picked = fileFromDesktop((e as CustomEvent).detail);
      if (!picked) return;
      e.preventDefault();
      setFile(picked);
      setName(safeName(picked.name));
      setOpen(true);
    };
    window.addEventListener("desktop:file-chosen", onChosen);
    return () => window.removeEventListener("desktop:file-chosen", onChosen);
  }, []);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      await adminApi.importDocument(projectId, name, file, importFormatOf(file.name) ?? "fcstd");
      toast.show(`Imported ${name}`);
      setOpen(false);
      setFile(null);
      setName("");
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The import failed. Retry in a moment.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)}>Import document</Button>
      <Dialog open={open} onClose={() => setOpen(false)} title="Import a document" description="The file becomes revision r0001. Your original file is not changed.">
        <form onSubmit={(e) => void submit(e)} className="form">
          <label className="field">
            <span>FreeCAD file (.FCStd) or geometry (.step, .stp, .iges, .igs)</span>
            <input className="input" type="file" accept={IMPORT_ACCEPT} onChange={(e) => { const f = e.target.files?.[0] ?? null; setFile(f); if (f && !name) setName(safeName(f.name)); }} />
          </label>
          <label className="field">
            <span>Document name</span>
            <input className="input mono" value={name} onChange={(e) => setName(e.target.value)} pattern="[A-Za-z0-9][A-Za-z0-9_\-]*" maxLength={80} required />
            <small className="muted">Letters, digits, - and _.</small>
          </label>
          {file && importFormatOf(file.name) !== null && importFormatOf(file.name) !== "fcstd" && <p className="note" data-testid="geometry-note">{GEOMETRY_ONLY_NOTE}</p>}
          {file && importFormatOf(file.name) === null && <p role="alert" className="note note--danger">This file type is not supported. Use .FCStd, .step, .stp, .iges or .igs.</p>}
          {error && <p role="alert" className="note note--danger">{error}</p>}
          <div className="ui-dialog__actions">
            <Button variant="secondary" type="button" onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" type="submit" disabled={busy || !file || !name || importFormatOf(file.name) === null}>Import</Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}

export function DocumentsTable({ projectId, docs }: { projectId: string; docs: DocumentRow[] }) {
  return (
    <table className="table" aria-label="Documents">
      <thead><tr><th scope="col">Document</th><th scope="col">Revisions</th><th scope="col">CAD system</th><th scope="col">Created</th></tr></thead>
      <tbody>
        {docs.map((d) => (
          <tr key={d.id}>
            <th scope="row"><Link to={`/projects/${projectId}/documents/${encodeURIComponent(d.name)}`} className="mono">{d.name}</Link>
              {d.document_type === "drawing" && <> <Chip>Drawing</Chip>{d.source_document && <span className="muted"> of <Link to={`/projects/${projectId}/documents/${encodeURIComponent(d.source_document)}`} className="mono">{d.source_document}</Link></span>}</>}
            </th>
            <td>{d.revision_count}</td>
            <td>{d.adapter_id ?? "—"}</td>
            <td>{formatWhen(d.created_at)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function JobsTable({ projectId, jobs, now = false }: { projectId: string; jobs: JobRow[]; now?: boolean }) {
  return (
    <table className="table" aria-label="Jobs">
      <thead><tr><th scope="col">Job</th><th scope="col">Status</th><th scope="col">{now ? "Updated" : "Created"}</th></tr></thead>
      <tbody>
        {jobs.map((j) => (
          <tr key={j.id}>
            <th scope="row"><Link to={`/projects/${projectId}/jobs/${j.id}`} className="mono">{j.id}</Link></th>
            <td><Chip tone={JOB_TONE[j.status]}>{JOB_LABEL[j.status]}</Chip></td>
            <td>{formatWhen(now ? j.updated_at : j.created_at)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function ProjectPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const docs = useLoad(() => adminApi.documents(projectId), `docs:${projectId}`);
  const select = useProjects((s) => s.select);
  const role = project.data?.role ?? null;
  const [params, setParams] = useSearchParams();
  const importing = params.get("import") === "1";
  const importOpened = useCallback(() => setParams({}, { replace: true }), [setParams]);
  return (
    <Page
      title={project.data?.name ?? "Project"}
      back={{ to: "/projects", label: "Projects" }}
      actions={
        <>
          <Link to="/" className="ui-button ui-button--secondary" onClick={() => select(projectId)}>Open chat</Link>
          {can(role, "import") && <ImportDocument projectId={projectId} onDone={docs.reload} openNow={importing} onOpened={importOpened} />}
        </>
      }
    >
      <Async state={project}>{(p) => <><p className="muted">{p.description || "No description."}</p><ProjectNav projectId={projectId} role={p.role} /></>}</Async>
      {importing && role && !can(role, "import") && <p className="note" role="status">Your role in this project does not allow importing files. Ask an organization admin for access.</p>}
      <h2 className="section">Documents</h2>
      <Async state={docs}>
        {(rows) =>
          rows.length === 0 ? (
            <Empty>No documents yet. Describe a part in a chat to create the first one{can(role, "import") ? ", or import a FreeCAD file" : ""}.</Empty>
          ) : (
            <DocumentsTable projectId={projectId} docs={rows} />
          )
        }
      </Async>
      <UploadedDrawings projectId={projectId} role={role} />
    </Page>
  );
}
