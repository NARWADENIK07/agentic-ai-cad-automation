import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Details } from "../../components/ui/Details";
import { ApiError } from "../../services/api";
import { adminApi, type AuditRow } from "../../services/admin-api";
import { EVENT_LABEL, eventFacts, eventTitle, isKnownEvent } from "./activity";
import { auditQuery, can, formatWhen } from "./model";
import { usePeople, type People } from "./people";
import { ErrorNote, Empty, Loading, Page } from "./ui";
import { ProjectNav, useProject } from "./Projects";

const EMPTY = { kind: "", actor: "", since: "", until: "" };
const OTHER = "?other"; // no event code and no user id looks like this
const EVENTS = Object.entries(EVENT_LABEL).sort((a, b) => a[1].localeCompare(b[1]));
/** The server filters by one exact code or person only, so "Other / unknown" reads the log here, this much at a time. */
export const SEARCH = { page: 200, pages: 20 };

function Event({ row, people }: { row: AuditRow; people: People }) {
  const { shown, folded } = eventFacts(row.kind, row.data);
  const ids = [{ label: "Event code", value: row.kind }, { label: "Event", value: row.id }, { label: "Person", value: row.actor }, ...(row.request_id ? [{ label: "Request", value: row.request_id }] : []), ...folded];
  return (
    <tr>
      <td>{formatWhen(row.timestamp)}</td>
      <th scope="row">{eventTitle(row.kind, row.data)}</th>
      <td data-label="Who">{people.name(row.actor)}</td>
      <td>
        {shown.length > 0 && <ul className="event-values">{shown.map((f, i) => <li key={i}><span className="muted">{f.label}:</span> <span>{f.value}</span></li>)}</ul>}
        <Details><ul className="event-values">{ids.map((f, i) => <li key={i}><span className="muted">{f.label}:</span> <span className="mono">{f.value}</span></li>)}</ul></Details>
      </td>
    </tr>
  );
}

export function AuditPage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const people = usePeople();
  const [draft, setDraft] = useState(EMPTY);
  const [applied, setApplied] = useState(EMPTY);
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [read, setRead] = useState(0); // events looked at by a search
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<ApiError | null>(null);
  const turn = useRef(0); // an answer that belongs to older filters is dropped
  const known = useRef(people.known);
  known.current = people.known;

  const otherKind = applied.kind === OTHER;
  const otherPerson = applied.actor === OTHER;
  const searching = otherKind || otherPerson;
  const wait = otherPerson && !people.ready; // who is unknown is only clear with the member list

  const load = useCallback(async (more: string | null) => {
    const mine = ++turn.current;
    setState("loading");
    setError(null);
    if (!more) {
      setRows([]);
      setCursor(null);
      setRead(0);
    }
    if (wait) return;
    const query = auditQuery({ ...applied, kind: otherKind ? "" : applied.kind, actor: otherPerson ? "" : applied.actor });
    let at = more;
    try {
      for (let n = 0; n < (searching ? SEARCH.pages : 1); n++) {
        const page = await adminApi.audit(projectId, query, at, searching ? SEARCH.page : undefined);
        if (mine !== turn.current) return;
        const found = searching ? page.items.filter((r) => (!otherKind || !isKnownEvent(r.kind)) && (!otherPerson || !known.current(r.actor))) : page.items;
        setRows((r) => [...r, ...found]);
        setRead((r) => r + page.items.length);
        at = page.next_cursor;
        setCursor(at);
        if (!at) break;
      }
      setState("ready");
    } catch (e) {
      if (mine !== turn.current) return;
      setError(e instanceof ApiError ? e : new ApiError(0, "INTERNAL_ERROR", "Something went wrong. Retry in a moment."));
      setState("error");
    }
  }, [projectId, applied, otherKind, otherPerson, searching, wait]);
  useEffect(() => {
    void load(null);
    return () => { turn.current += 1; };
  }, [load]);

  const role = project.data?.role ?? null;
  const day = (key: "since" | "until", label: string) => (
    <label className="field field--inline">
      <span>{label}</span>
      <input className="input" type="date" value={draft[key]} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} />
    </label>
  );
  const choice = (key: "kind" | "actor", label: string, all: string, options: { id: string; name: string }[]) => (
    <label className="field field--inline">
      <span>{label}</span>
      <select className="input" value={draft[key]} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}>
        <option value="">{all}</option>
        {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        <option value={OTHER}>Other / unknown</option>
      </select>
    </label>
  );
  const partly = searching && state !== "loading" && (cursor !== null || state === "error");
  return (
    <Page title="Activity" back={{ to: `/projects/${projectId}`, label: project.data?.name ?? "Project" }} wide>
      <ProjectNav projectId={projectId} role={role} />
      {project.data && !can(role, "read_audit") ? (
        <div role="alert" className="note note--danger"><p>Your role does not allow reading the audit log. Ask an organization admin for access.</p></div>
      ) : (
        <>
          <form className="filters" aria-label="Filters" onSubmit={(e) => { e.preventDefault(); setApplied({ ...draft }); }}>
            {choice("kind", "What happened", "Everything", EVENTS.map(([id, name]) => ({ id, name })))}
            {choice("actor", "Who", "Everyone", people.options)}
            {day("since", "From")}
            {day("until", "To")}
            <Button type="submit" variant="secondary">Apply filters</Button>
            <Button type="button" variant="ghost" onClick={() => { setDraft(EMPTY); setApplied({ ...EMPTY }); }}>Clear</Button>
          </form>
          {people.failed && <p className="note" role="note">The list of members could not be read, so other people are shown as unknown.</p>}
          {searching && (
            <p className={partly ? "note note--warning" : "muted"} role="status" data-testid="search-state">
              {state === "loading" ? `Searching the log for what the app does not know. ${read} events read so far.`
                : partly ? `This list is not complete. ${read === 0 ? "No event could be searched." : `Only the newest ${read === 1 ? "event was" : `${read} events were`} searched, older ones were not.`}`
                : `The search is complete: ${read === 1 ? "the only event was" : `all ${read} events were`} searched.`}
            </p>
          )}
          {state === "error" && error ? <ErrorNote error={error} onRetry={() => void load(cursor)} /> : null}
          {state === "loading" && rows.length === 0 ? <Loading /> : null}
          {state === "ready" && rows.length === 0 && !partly ? <Empty>No events match. Actions on documents, plans and approvals are recorded here.</Empty> : null}
          {rows.length > 0 && (
            <table className="table table--stack" aria-label="Audit events">
              <thead><tr><th scope="col">When</th><th scope="col">What happened</th><th scope="col">Who</th><th scope="col">Values</th></tr></thead>
              <tbody>{rows.map((r) => <Event key={r.id} row={r} people={people} />)}</tbody>
            </table>
          )}
          {cursor && state !== "error" && (
            <div className="toolbar">
              {!searching && <span className="muted">Older events are not shown yet.</span>}
              <Button variant="secondary" onClick={() => void load(cursor)} disabled={state === "loading"}>{searching ? "Search older events" : "Load more"}</Button>
            </div>
          )}
        </>
      )}
    </Page>
  );
}
