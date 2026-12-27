import { useEffect, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Dialog } from "../../components/ui/Dialog";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { intakeApi, type UploadedDrawing } from "../../services/intake-api";
import { can, formatWhen } from "../workspace/model";
import { Async, Empty, useLoad } from "../workspace/ui";
import { SourceViewer } from "./SourceViewer";
import "./intake.css";

const STATUS = { reading: "Reading", ready: "Read", failed: "Interrupted" } as const;
const TONE = { reading: "selected", ready: "neutral", failed: "danger" } as const;
const POLL_MS = 3000;

/** Drawings that were uploaded in a chat: open the original, or delete it (F34). */
export function UploadedDrawings({ projectId, role }: { projectId: string; role: string | null }) {
  const [cursors, setCursors] = useState<string[]>([]); // one entry per page after the first
  const cursor = cursors.at(-1);
  const page = useLoad(() => intakeApi.list(projectId, cursor), `drawings:${projectId}:${cursor ?? ""}`);
  const [shown, setShown] = useState<UploadedDrawing | null>(null);
  const [leaving, setLeaving] = useState<UploadedDrawing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const { reload } = page;

  const reading = page.data?.items.some((d) => d.status === "reading") ?? false;
  useEffect(() => {
    if (!reading) return;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [reading, reload]);

  const remove = async () => {
    if (!leaving) return;
    setBusy(true);
    setError(null);
    try {
      await intakeApi.remove(projectId, leaving.id);
      toast.show("Deleted drawing");
      setLeaving(null);
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The drawing was not deleted. Retry in a moment.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label="Uploaded drawings" className="uploads">
      <h2 className="section">Uploaded drawings</h2>
      <Async state={page}>
        {({ items, next_cursor, retention_days }) => (
          <>
            {retention_days !== null && <p className="muted">Retention setting: {retention_days} {retention_days === 1 ? "day" : "days"} (not deleted automatically yet)</p>}
            {items.length === 0 ? (
              <Empty>No uploaded drawings. Attach a PDF, PNG or JPEG in a chat to read its dimensions.</Empty>
            ) : (
              <table className="table" aria-label="Uploaded drawings">
                <thead><tr><th scope="col">Drawing</th><th scope="col">Status</th><th scope="col">Uploaded</th><th scope="col">Actions</th></tr></thead>
                <tbody>
                  {items.map((d) => (
                    <tr key={d.id}>
                      <th scope="row">{d.name}</th>
                      <td><Chip tone={TONE[d.status]}>{STATUS[d.status]}</Chip>{d.value_count !== null && <span className="muted"> {d.value_count} {d.value_count === 1 ? "value" : "values"}</span>}</td>
                      <td>{formatWhen(d.uploaded_at)}</td>
                      <td className="actions">
                        {d.status === "ready" && <Button aria-label={`Open ${d.name}`} onClick={() => setShown(d)}>Open</Button>}{" "}
                        {d.status !== "reading" && can(role, "delete_upload") && <Button variant="ghost" aria-label={`Delete ${d.name}`} onClick={() => { setError(null); setLeaving(d); }}>Delete</Button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {(cursors.length > 0 || next_cursor) && (
              <div className="toolbar">
                <Button disabled={cursors.length === 0} onClick={() => setCursors((c) => c.slice(0, -1))}>Newer</Button>
                <Button disabled={!next_cursor} onClick={() => next_cursor && setCursors((c) => [...c, next_cursor])}>Older</Button>
              </div>
            )}
          </>
        )}
      </Async>
      <Dialog open={shown !== null} onClose={() => setShown(null)} title={shown?.name ?? ""} actions={<Button onClick={() => setShown(null)}>Close</Button>}>
        {shown && <SourceViewer projectId={projectId} drawingId={shown.id} name={shown.name} />}
      </Dialog>
      <Dialog
        open={leaving !== null}
        onClose={() => setLeaving(null)}
        title="Delete this drawing?"
        description={`${leaving?.name ?? ""} and the values read from it are removed. Parts already made from it stay, with the values you confirmed.`}
        actions={
          <>
            <Button onClick={() => setLeaving(null)}>Cancel</Button>
            <Button variant="danger" disabled={busy} onClick={() => void remove()}>Delete drawing</Button>
          </>
        }
      >
        {error && <p role="alert" className="note note--danger">{error}</p>}
      </Dialog>
    </section>
  );
}
