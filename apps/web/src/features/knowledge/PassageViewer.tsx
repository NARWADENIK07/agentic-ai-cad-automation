import { useEffect, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Dialog } from "../../components/ui/Dialog";
import { ApiError } from "../../services/api";
import { knowledgeApi, type KnowledgeDocument, type Place, type StoredPassage } from "../../services/knowledge-api";
import { Loading } from "../workspace/ui";
import { placeOf } from "./model";
import "./knowledge.css";

/** The text of an uploaded document. React writes it as text: markup in it stays visible and does nothing. */
export function PassageText({ text }: { text: string }) {
  return <blockquote className="passage__text">{text}</blockquote>;
}

/** One cited passage. */
export function PassageDialog({ passage, onClose }: { passage: (Place & { document_name: string; text: string | null }) | null; onClose: () => void }) {
  return (
    <Dialog open={passage !== null} onClose={onClose} title={passage?.document_name ?? ""} description={passage ? placeOf(passage) || undefined : undefined} actions={<Button onClick={onClose}>Close</Button>}>
      {passage && (
        <div className="passage__scroll" role="region" aria-label="Passage" tabIndex={0}>
          {passage.text === null ? <p className="muted">This document was deleted, so its passage can no longer be shown.</p> : <PassageText text={passage.text} />}
        </div>
      )}
    </Dialog>
  );
}

/** All passages of one document, in order, 20 at a time. */
export function PassageViewer({ projectId, doc, onClose }: { projectId: string; doc: KnowledgeDocument | null; onClose: () => void }) {
  return (
    <Dialog open={doc !== null} onClose={onClose} title={doc?.name ?? ""} description="The text as it was read from the file, cut into passages." actions={<Button onClick={onClose}>Close</Button>}>
      {doc && <Passages key={doc.id} projectId={projectId} doc={doc} />}
    </Dialog>
  );
}

function Passages({ projectId, doc }: { projectId: string; doc: KnowledgeDocument }) {
  const [rows, setRows] = useState<StoredPassage[]>([]);
  const [cursor, setCursor] = useState<string | null>("");
  const [want, setWant] = useState(0); // one more page each time this changes
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  useEffect(() => {
    let live = true;
    setBusy(true);
    setError(null);
    knowledgeApi.passages(projectId, doc.id, cursor || undefined).then(
      (page) => {
        if (!live) return;
        setRows((r) => [...r, ...page.items.filter((p) => !r.some((x) => x.chunk_id === p.chunk_id))]);
        setCursor(page.next_cursor);
        setBusy(false);
      },
      (e: unknown) => {
        if (!live) return;
        setError(e instanceof ApiError ? e.message : "The passages were not loaded. Retry in a moment.");
        setBusy(false);
      },
    );
    return () => {
      live = false;
    };
    // the cursor changes with every answer and must not load the next page by itself
  }, [projectId, doc.id, want]);
  return (
    <>
      <div className="passage__scroll" role="region" aria-label="Passages" tabIndex={0}>
        <ol className="passages">
          {rows.map((p) => (
            <li key={p.chunk_id}>
              {placeOf(p) && <p className="muted">{placeOf(p)}</p>}
              <PassageText text={p.text} />
            </li>
          ))}
        </ol>
        {busy && rows.length === 0 && <Loading rows={2} />}
        {error && <p role="alert" className="note note--danger">{error}</p>}
      </div>
      {(error || cursor) && <Button disabled={busy} onClick={() => setWant((n) => n + 1)}>{error ? "Retry" : "Show more"}</Button>}
      {!busy && !error && <p className="muted">{rows.length} of {doc.chunk_count} passages</p>}
    </>
  );
}
