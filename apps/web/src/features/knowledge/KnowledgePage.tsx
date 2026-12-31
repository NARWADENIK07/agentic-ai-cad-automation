import { useEffect, useRef, useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Dialog } from "../../components/ui/Dialog";
import { useToast } from "../../components/ui/Toast";
import { adminApi } from "../../services/admin-api";
import { ApiError } from "../../services/api";
import { knowledgeApi, type KnowledgeDocument, type SearchResult } from "../../services/knowledge-api";
import { can, formatWhen, isActive } from "../workspace/model";
import { ProjectNav, useProject } from "../workspace/Projects";
import { Async, Empty, Page, useLoad } from "../workspace/ui";
import { KIND_NAME, KNOWLEDGE_ACCEPT, PASSAGES_LABEL, placeOf } from "./model";
import { PassageText, PassageViewer } from "./PassageViewer";
import { RulePacks } from "./RulePacks";
import "./knowledge.css";

const POLL_MS = 2000;
const FILE_TYPES = "PDF, Word, Markdown or text files, up to 20 MB each.";
const message = (e: unknown, otherwise: string) => (e instanceof ApiError ? e.message : otherwise);

/** Reference documents and rule packs of a project (F35). A viewer sees everything and changes nothing. */
export function KnowledgePage() {
  const { projectId = "" } = useParams();
  const project = useProject(projectId);
  const role = project.data?.role ?? null;
  return (
    <Page title="Knowledge" back={{ to: `/projects/${projectId}`, label: project.data?.name ?? "Project" }}>
      <ProjectNav projectId={projectId} role={role} />
      <p className="muted">Ask about these documents in a chat. Answers cite the passage they come from and never set a dimension.</p>
      <Documents key={`d-${projectId}`} projectId={projectId} role={role} />
      <Search key={`s-${projectId}`} projectId={projectId} />
      <RulePacks key={`r-${projectId}`} projectId={projectId} role={role} />
    </Page>
  );
}

interface Problem {
  id: string;
  text: string;
}

function Documents({ projectId, role }: { projectId: string; role: string | null }) {
  const docs = useLoad(() => knowledgeApi.list(projectId), `knowledge:${projectId}`);
  const input = useRef<HTMLInputElement>(null);
  const watched = useRef(new Map<string, string>()); // job id -> file name, until the job has ended
  const [problems, setProblems] = useState<Problem[]>([]);
  const [sending, setSending] = useState(false);
  const [shown, setShown] = useState<KnowledgeDocument | null>(null);
  const [leaving, setLeaving] = useState<KnowledgeDocument | null>(null);
  const [leaveError, setLeaveError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const edit = can(role, "edit_knowledge");
  const { reload, data } = docs;
  const waiting = (data?.indexing.length ?? 0) > 0;

  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, reload]);

  // An upload that left the list has ended: its job says how. A failed one keeps nothing, so only this page can tell.
  useEffect(() => {
    if (!data) return;
    const running = new Set(data.indexing.map((i) => i.job_id));
    for (const i of data.indexing) watched.current.set(i.job_id, i.name);
    for (const [job, name] of [...watched.current]) {
      if (running.has(job)) continue;
      watched.current.delete(job);
      adminApi.job(projectId, job).then(
        (j) => {
          if (isActive(j.status)) {
            watched.current.set(job, name); // the list was older than this upload
            reload();
          } else if (j.status !== "completed") {
            setProblems((p) => [...p, { id: job, text: j.status === "cancelled" ? `${name} was not added: the job was cancelled.` : `${name} was not added. ${j.error?.message ?? "Retry in a moment."}` }]);
          }
        },
        () => setProblems((p) => [...p, { id: job, text: `The result for ${name} could not be read. Check the list below.` }]),
      );
    }
  }, [data, projectId, reload]);

  const upload = async (files: File[]) => {
    setSending(true);
    setProblems([]);
    for (const file of files) {
      try {
        const { job_id } = await knowledgeApi.upload(projectId, file, crypto.randomUUID());
        watched.current.set(job_id, file.name);
      } catch (e) {
        setProblems((p) => [...p, { id: crypto.randomUUID(), text: `${file.name} was not added. ${message(e, "Retry in a moment.")}` }]);
      }
    }
    setSending(false);
    reload();
  };
  const remove = async () => {
    if (!leaving) return;
    setBusy(true);
    setLeaveError(null);
    try {
      await knowledgeApi.remove(projectId, leaving.id);
      toast.show("Deleted document");
      setLeaving(null);
      reload();
    } catch (e) {
      setLeaveError(message(e, "The document was not deleted. Retry in a moment."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label="Reference documents" className="knowledge__section">
      <div className="page__titlerow">
        <h2 className="section">Reference documents</h2>
        {edit && (
          <>
            <input ref={input} type="file" multiple accept={KNOWLEDGE_ACCEPT} hidden data-testid="knowledge-file" onChange={(e) => { const files = [...(e.target.files ?? [])]; e.target.value = ""; if (files.length > 0) void upload(files); }} />
            <Button variant="primary" disabled={sending} onClick={() => input.current?.click()}>{sending ? "Uploading…" : "Add documents"}</Button>
          </>
        )}
      </div>
      {problems.map((p) => <p key={p.id} role="alert" className="note note--danger">{p.text}</p>)}
      {waiting && <p className="muted">Indexing: the file is being read. It can be searched when it is ready.</p>}
      {edit && (data?.items.length ?? 0) + (data?.indexing.length ?? 0) > 0 && <p className="muted">{FILE_TYPES}</p>}
      <Async state={docs}>
        {({ items, indexing }) =>
          items.length + indexing.length === 0 ? (
            <Empty>No documents yet.{edit ? ` Add ${FILE_TYPES}` : ""}</Empty>
          ) : (
            <table className="table table--stack" aria-label="Reference documents">
              <thead><tr><th scope="col">Document</th><th scope="col">Status</th><th scope="col">Added</th><th scope="col">Actions</th></tr></thead>
              <tbody>
                {/* A document is saved just before its job ends: then it is in both lists, and only "Ready" is shown. */}
                {indexing.filter((i) => !items.some((d) => d.id === i.document_id)).map((i) => (
                  <tr key={i.document_id}>
                    <th scope="row" className="knowledge__name">{i.name}</th>
                    <td data-label="Status"><Chip tone="selected">Indexing</Chip></td>
                    <td data-label="Added">—</td>
                    <td />
                  </tr>
                ))}
                {items.map((d) => (
                  <tr key={d.id}>
                    <th scope="row" className="knowledge__name">{d.name}</th>
                    <td data-label="Status"><Chip>Ready</Chip> <span className="muted">{KIND_NAME[d.kind] ?? d.kind}, {d.chunk_count} {d.chunk_count === 1 ? "passage" : "passages"}</span></td>
                    <td data-label="Added">{formatWhen(d.created_at)}</td>
                    <td className="actions">
                      <Button aria-label={`Show passages of ${d.name}`} onClick={() => setShown(d)}>Show passages</Button>{" "}
                      {edit && <Button variant="ghost" aria-label={`Delete ${d.name}`} onClick={() => { setLeaveError(null); setLeaving(d); }}>Delete</Button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        }
      </Async>
      <PassageViewer projectId={projectId} doc={shown} onClose={() => setShown(null)} />
      <Dialog
        open={leaving !== null}
        onClose={() => setLeaving(null)}
        title="Delete this document?"
        description={`${leaving?.name ?? ""} and its passages are removed. Answers already given stay in their chats, without the passages.`}
        actions={
          <>
            <Button onClick={() => setLeaving(null)}>Cancel</Button>
            <Button variant="danger" disabled={busy} onClick={() => void remove()}>Delete document</Button>
          </>
        }
      >
        {leaveError && <p role="alert" className="note note--danger">{leaveError}</p>}
      </Dialog>
    </section>
  );
}

function Search({ projectId }: { projectId: string }) {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<SearchResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!query.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await knowledgeApi.search(projectId, query.trim()));
    } catch (e2) {
      setResult(null);
      setError(message(e2, "The search did not finish. Retry in a moment."));
    } finally {
      setBusy(false);
    }
  };
  const hits = result?.hits.filter((h) => h.score > 0) ?? []; // a score of 0 shares nothing with the question
  const left = result?.not_searched?.length ?? 0;
  return (
    <section aria-label="Search the documents" className="knowledge__section">
      <h2 className="section">Search the documents</h2>
      <form className="knowledge__search" role="search" onSubmit={(e) => void submit(e)}>
        <label className="field">
          <span>Words or a question</span>
          <input className="input" value={query} maxLength={500} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <Button type="submit" disabled={busy || !query.trim()}>{busy ? "Searching…" : "Search"}</Button>
      </form>
      {error && <p role="alert" className="note note--danger">{error}</p>}
      <div role="status">
        {result && hits.length === 0 && <p className="muted">No passage was found.</p>}
        {hits.length > 0 && <p className="muted">{PASSAGES_LABEL}</p>}
        {left > 0 && <p className="muted">{left} {left === 1 ? "document" : "documents"} could not be searched. Delete and add {left === 1 ? "it" : "them"} again.</p>}
      </div>
      {hits.length > 0 && (
        <ol className="passages" aria-label="Closest passages">
          {hits.map((h) => (
            <li key={`${h.citation.document_id}-${h.chunk_id}`}>
              <p><strong>{h.citation.document_name}</strong>{placeOf(h.citation) && <span className="muted"> · {placeOf(h.citation)}</span>}</p>
              <PassageText text={h.text} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
