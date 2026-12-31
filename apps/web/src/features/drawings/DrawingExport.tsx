import { useRef, useState } from "react";
import { Button } from "../../components/ui/Button";
import { ApiError } from "../../services/api";
import { drawingsApi, type DrawingExportResult, type DrawingFormat, type Sheet } from "../../services/drawings-api";
import { saveBytes } from "../../services/save-bytes";
import { formatSize } from "../artifacts/model";
import { ChecksTable, Warnings } from "./parts";
import { EXPORT_FORMATS, NOT_CERTIFIED, checkBytes, checkSummary, exportFileName, orderChecks } from "./model";

const message = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

/**
 * Export of the revision shown (F33 web step 3). First the server makes the file and says what it lacks; only then
 * is there a Download button. The file is saved, never opened.
 */
export function DrawingExport({ projectId, sheet }: { projectId: string; sheet: Sheet }) {
  const [busy, setBusy] = useState<DrawingFormat | "download" | null>(null);
  const [result, setResult] = useState<DrawingExportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState("");
  const running = useRef(false);
  // One key per format until the server has answered: a second try after a lost answer gets the same export.
  const keys = useRef(new Map<DrawingFormat, string>());

  const act = async (what: DrawingFormat | "download", work: () => Promise<void>, fallback: string) => {
    if (running.current) return;
    running.current = true;
    setBusy(what);
    setError(null);
    setDone("");
    try {
      await work();
    } catch (e) {
      setError(message(e, fallback));
    } finally {
      running.current = false;
      setBusy(null);
    }
  };

  const make = (format: DrawingFormat) => act(format, async () => {
    setResult(null);
    const key = keys.current.get(format) ?? crypto.randomUUID();
    keys.current.set(format, key);
    const made = await drawingsApi.export(projectId, sheet.document, format, sheet.revision.id, key);
    keys.current.delete(format);
    setResult(made);
  }, "The export failed. Retry in a moment.");

  const download = (made: DrawingExportResult) => act("download", async () => {
    const bytes = await drawingsApi.exportBytes(made.download_url);
    const integrity = await checkBytes(bytes, made.sha256);
    if (integrity === "mismatch") {
      setError("The file was damaged on the way and is not saved. Try the download again.");
      return;
    }
    const name = exportFileName(sheet, made.format);
    saveBytes(bytes, name);
    setDone(`Saved ${name}.${integrity === "unchecked" ? " This browser could not check it for transfer errors." : ""}`);
  }, "The download failed. Retry in a moment.");

  const open = result ? orderChecks(result.validation.checks).filter((c) => c.status !== "pass") : [];
  return (
    <section aria-labelledby="sheet-export" className="sheet__section" data-testid="drawing-export">
      <h3 id="sheet-export" className="section">Export this drawing</h3>
      <p className="muted">After an export you see the limits and warnings of the file before you download it.</p>
      <ul className="plain-list sheet-export__formats" aria-label="Export formats">
        {EXPORT_FORMATS.map((f) => (
          <li key={f.format}>
            <Button variant="secondary" disabled={busy !== null} onClick={() => void make(f.format)} aria-label={`Export ${f.format}`}>
              {busy === f.format ? "Exporting…" : `Export ${f.format}`}
            </Button>
            <span className="muted">{f.summary}</span>
          </li>
        ))}
      </ul>
      <p aria-live="polite" className={result || busy ? "" : "sheet-export__quiet"} data-testid="export-status">
        {busy === "download" ? "Downloading…" : busy ? `Making the ${busy} file…` : done || (result ? `The ${result.format} file is ready. ${result.warnings.length ? "Read what it lacks before you download it." : ""}` : "")}
      </p>
      {error && <p role="alert" className="note note--danger">{error}</p>}
      {result && (
        <div className="note sheet__section" data-testid="export-result">
          <p>{result.limits.summary}</p>
          {result.limits.loses.length > 0 && <p>This format does not contain: {result.limits.loses.join(", ")}.</p>}
          <Warnings warnings={result.warnings} label={`Warnings for the ${result.format} file`} none="No warnings for this file." />
          <p>{checkSummary(result.validation.checks)}</p>
          {open.length > 0 && <ChecksTable label={`Checks of the ${result.format} file to look at`} checks={open} />}
          <p className="muted">{NOT_CERTIFIED}</p>
          <div className="sheet-export__download">
            <Button variant="primary" disabled={busy !== null} onClick={() => void download(result)}>Download {result.format}</Button>
            <span className="muted">{exportFileName(sheet, result.format)}, {formatSize(result.size_bytes)}</span>
          </div>
        </div>
      )}
    </section>
  );
}
