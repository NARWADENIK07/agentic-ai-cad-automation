import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { ApiError } from "../../services/api";
import { adminApi, type AuditRow } from "../../services/admin-api";
import { auditQuery, auditSummary, can, formatWhen } from "./model";
import { ErrorNote, Empty, Loading, Page } from "./ui";
import { ProjectNav, useProject } from "./Projects";

const EMPTY = { kind: "", actor: "", since: "", until: "" };

export function AuditPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const [draft, setDraft] = useState(EMPTY);
  const [applied, setApplied] = useState(EMPTY);
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<ApiError | null>(null);

  const load = useCallback(async (more: string | null) => {
    setState("loading");
    try {
      const page = await adminApi.audit(projectId, auditQuery(applied), more);
      setRows((r) => (more ? [...r, ...page.items] : page.items));
      setCursor(page.next_cursor);
      setState("ready");
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "INTERNAL_ERROR", "Something went wrong. Retry in a moment."));
      setState("error");
    }
  }, [projectId, applied]);
  useEffect(() => void load(null), [load]);

  const role = project.data?.role ?? null;
  const field = (key: keyof typeof EMPTY, label: string, type = "text") => (
    <label className="field field--inline">
      <span>{label}</span>
      <input className="input" type={type} value={draft[key]} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} />
    </label>
  );
  return (
    <Page title="Activity" back={{ to: `/projects/${projectId}`, label: project.data?.name ?? "Project" }} wide>
      <ProjectNav projectId={projectId} role={role} />
      {project.data && !can(role, "read_audit") ? (
        <div role="alert" className="note note--danger"><p>Your role does not allow reading the audit log. Ask an organization admin for access.</p></div>
      ) : (
        <>
          <form className="filters" aria-label="Filters" onSubmit={(e) => { e.preventDefault(); setApplied(draft); }}>
            {field("kind", "Event kind")}
            {field("actor", "Actor")}
            {field("since", "From", "date")}
            {field("until", "To", "date")}
            <Button type="submit" variant="secondary">Apply filters</Button>
            <Button type="button" variant="ghost" onClick={() => { setDraft(EMPTY); setApplied(EMPTY); }}>Clear</Button>
          </form>
          {state === "error" && error ? <ErrorNote error={error} onRetry={() => void load(null)} /> : null}
          {state === "loading" && rows.length === 0 ? <Loading /> : null}
          {state === "ready" && rows.length === 0 ? <Empty>No events match. Actions on documents, plans and approvals are recorded here.</Empty> : null}
          {rows.length > 0 && (
            <table className="table" aria-label="Audit events">
              <thead><tr><th scope="col">When</th><th scope="col">Event</th><th scope="col">Actor</th><th scope="col">Details</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>{formatWhen(r.timestamp)}</td>
                    <th scope="row" className="mono">{r.kind}</th>
                    <td className="mono">{r.actor}</td>
                    <td className="muted">{auditSummary(r.data)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {cursor && <Button variant="secondary" onClick={() => void load(cursor)} disabled={state === "loading"}>Load more</Button>}
        </>
      )}
    </Page>
  );
}
