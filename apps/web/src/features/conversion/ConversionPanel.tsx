import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { useToast } from "../../components/ui/Toast";
import { CheckIcon, CrossIcon } from "../../components/ui/icons";
import { ApiError } from "../../services/api";
import { adminApi, type ExportResult, type InspectView } from "../../services/admin-api";
import { EXPORT_CHOICES, GEOMETRY_ONLY_NOTE, isGeometryOnly, recognizedRows, roundTripLine, unrecognizedLine, type ExportFormat } from "./model";

/** Geometry-only label, recognized features and the export choices of a document (F22). */
export function ConversionPanel({ projectId, doc, inspect, onSave }: {
  projectId: string; doc: string; inspect: InspectView | null; onSave: (url: string, fileName: string) => Promise<void>;
}) {
  const [busy, setBusy] = useState<ExportFormat | null>(null);
  const [result, setResult] = useState<ExportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();
  const geometryOnly = isGeometryOnly(inspect?.provenance);
  const rows = recognizedRows(inspect?.recognized);
  const missing = unrecognizedLine(inspect?.recognized);

  const run = async (format: ExportFormat) => {
    setBusy(format);
    setError(null);
    setResult(null);
    try {
      setResult(await adminApi.exportDocument(projectId, doc, format));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The export failed. Retry in a moment.");
    } finally {
      setBusy(null);
    }
  };
  const download = async () => {
    if (!result) return;
    try {
      await onSave(result.download_url, `${doc}.${result.format.toLowerCase()}`);
      toast.show(`Downloaded ${doc}.${result.format.toLowerCase()}`);
    } catch (e) {
      toast.show(e instanceof ApiError ? e.message : "The download failed. Retry in a moment.");
    }
  };

  return (
    <section aria-label="Geometry and conversion" className="conversion" data-testid="conversion">
      {geometryOnly && (
        <div className="note" data-testid="geometry-only">
          <p><Chip tone="warning">Geometry only</Chip> {GEOMETRY_ONLY_NOTE}</p>
          <h3 className="section">Recognized, not original</h3>
          {rows.length === 0 ? <p className="muted">No features were recognized.</p> : (
            <ul className="facts">{rows.map((r, i) => <li key={i}>{r}</li>)}</ul>
          )}
          {missing && <p className="muted">{missing}</p>}
        </div>
      )}
      <h2 className="section">Export to another format</h2>
      <ul className="exports" aria-label="Export formats">
        {EXPORT_CHOICES.map((c) => (
          <li key={c.format}>
            <Button variant="secondary" disabled={busy !== null} onClick={() => void run(c.format)} aria-label={`Export as ${c.label}`}>
              {busy === c.format ? "Exporting…" : `Export ${c.label}`}
            </Button>
            <span className="muted">{c.summary}</span>
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="note note--danger">{error}</p>}
      {result && (
        <div className="note" data-testid="export-result">
          <p className="export-result__line"><span className="status">{result.round_trip.status === "pass" ? <><CheckIcon />Passed</> : <><CrossIcon />Failed</>}</span> {roundTripLine(result.round_trip)}</p>
          <p className="muted">Keeps: {result.limits.keeps.join("; ")}. Loses: {result.limits.loses.join("; ")}.</p>
          <Button variant="primary" onClick={() => void download()}>Download {result.format}</Button>
        </div>
      )}
    </section>
  );
}
