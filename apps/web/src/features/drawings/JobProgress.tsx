import type { ReactNode } from "react";
import { Button } from "../../components/ui/Button";
import type { Progress } from "./wizard-model";

/** The state of a drawing job, for the wizard and the editor. */
export function JobProgress({ progress, busy, onCancel, again, children }: { progress: Progress; busy: boolean; onCancel?: () => void; again: string; children?: ReactNode }) {
  return (
    <section aria-label="Progress" className={`note ${progress.state === "failed" ? "note--danger" : ""}`} data-testid="wizard-progress" data-state={progress.state}>
      <p role={progress.state === "failed" ? "alert" : "status"}>{progress.state === "running" ? `Step ${progress.step} of ${progress.steps}: ${progress.text}` : progress.text}</p>
      {busy && <progress aria-label="Making the drawing" max={progress.steps || 1} value={progress.steps ? progress.step : undefined} />}
      {busy && <p className="muted">If you leave this page, the drawing will still be made. The list of jobs shows when it is ready.</p>}
      {busy && onCancel && <Button variant="secondary" onClick={onCancel}>Cancel</Button>}
      {(progress.state === "failed" || progress.state === "cancelled") && <p className="muted">{again}</p>}
      {children}
    </section>
  );
}
