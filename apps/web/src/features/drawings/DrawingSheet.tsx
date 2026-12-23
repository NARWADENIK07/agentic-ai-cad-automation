import { useState } from "react";
import { Link } from "react-router-dom";
import { CheckIcon, CrossIcon, DashIcon, WarnIcon } from "../../components/ui/icons";
import type { Rev } from "../../services/admin-api";
import { drawingsApi, type Sheet, type SheetCheck } from "../../services/drawings-api";
import { revisionTag } from "../artifacts/model";
import { Async, useLoad } from "../workspace/ui";
import { DrawingPreview } from "./DrawingPreview";
import { PROJECTION_LABEL, SOURCE_LABEL, checkSummary, fieldLabel, orderChecks, previewAlt, staleText, valueText } from "./model";
import "./drawings.css";

const STATUS: Record<string, [string, React.ReactNode]> = {
  pass: ["Pass", <CheckIcon key="p" />],
  fail: ["Fail", <CrossIcon key="f" />],
  warn: ["Warning", <WarnIcon key="w" />],
  unmeasured: ["Not measured", <DashIcon key="u" />],
};

/** A table that scrolls sideways on a narrow screen, also with the arrow keys. */
function Table({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="sheet__scroll" role="group" aria-label={`${label}, scrolls sideways`} tabIndex={0}>
      <table className="table" aria-label={label}>{children}</table>
    </div>
  );
}

function ChecksTable({ label, checks }: { label: string; checks: SheetCheck[] }) {
  return (
    <Table label={label}>
      <thead><tr><th scope="col">Result</th><th scope="col">Check</th><th scope="col">Expected</th><th scope="col">Measured</th></tr></thead>
      <tbody>
        {checks.map((c) => {
          const [text, icon] = STATUS[c.status] ?? [c.status, null];
          return (
            <tr key={c.id}>
              <td><span className="status">{icon}{text}</span></td>
              <th scope="row"><span className="mono">{c.id}</span>{c.message && <p className="muted">{c.message}</p>}</th>
              <td className="mono">{valueText(c.expected, c.unit)}</td>
              <td className="mono">{valueText(c.measured, c.unit)}</td>
            </tr>
          );
        })}
      </tbody>
    </Table>
  );
}

function Checks({ checks }: { checks: SheetCheck[] }) {
  const ordered = orderChecks(checks);
  const open = ordered.filter((c) => c.status !== "pass");
  const passed = ordered.filter((c) => c.status === "pass");
  return (
    <section aria-labelledby="sheet-checks" className="sheet__section">
      <h3 id="sheet-checks" className="section">Checks</h3>
      <p data-testid="check-summary">{checkSummary(checks)}</p>
      {open.length > 0 && <ChecksTable label="Checks to look at" checks={open} />}
      {passed.length > 0 && <details><summary>Show passed checks ({passed.length})</summary><ChecksTable label="Passed checks" checks={passed} /></details>}
      <p className="muted">Geometric checks only. This does not certify the drawing.</p>
    </section>
  );
}

function Warnings({ warnings }: { warnings: Sheet["warnings"] }) {
  if (warnings.length === 0) return <p className="muted" data-testid="no-warnings">No warnings.</p>;
  return (
    <ul className="plain-list" aria-label="Warnings">
      {warnings.map((w, i) => (
        <li key={`${w.code}-${i}`} className="note sheet__warning"><span className="status"><WarnIcon /><strong>Warning</strong> <span className="mono">{w.code}</span></span><p>{w.message}</p></li>
      ))}
    </ul>
  );
}

function SheetBody({ projectId, sheet }: { projectId: string; sheet: Sheet }) {
  const stale = staleText(sheet);
  const part = `/projects/${projectId}/documents/${encodeURIComponent(sheet.source.document)}`;
  const viewText = new Map(sheet.requested_views.map((v) => [v.id, v.label ? `${v.kind} ${v.label}` : (v.direction ?? v.kind)]));
  return (
    <>
      {!sheet.is_head && <p className="note" data-testid="old-revision">This is an older revision ({revisionTag(sheet.revision.number)}). It is read-only.</p>}
      {stale && (
        <div className="note sheet__warning" role="status" data-testid="stale">
          <span className="status"><WarnIcon /><strong>Out of date</strong></span>
          <p>{stale}</p>
          {sheet.stale_reason !== "source_missing" && <Link to={part}>Open the part {sheet.source.document}</Link>}
        </div>
      )}
      <Warnings warnings={sheet.warnings} />
      <DrawingPreview url={sheet.preview_url} alt={previewAlt(sheet)} />
      <ul className="facts">
        <li>Made from {sheet.stale_reason === "source_missing" ? <span className="mono">{sheet.source.document}</span> : <Link to={part} className="mono">{sheet.source.document}</Link>}</li>
        <li>{sheet.standard}, {PROJECTION_LABEL[sheet.projection] ?? sheet.projection} projection</li>
        <li>Sheet {sheet.sheet}, scale {sheet.scale.drawn}{sheet.scale.requested === "auto" ? " (chosen by the app)" : ""}</li>
      </ul>
      <Checks checks={sheet.validation.checks} />
      <section aria-labelledby="sheet-dims" className="sheet__section">
        <h3 id="sheet-dims" className="section">Dimensions</h3>
        <Table label="Dimensions">
          <thead><tr><th scope="col">Dimension</th><th scope="col">On the sheet (mm)</th><th scope="col">View</th><th scope="col">Where the value comes from</th></tr></thead>
          <tbody>
            {sheet.dimensions.map((d) => (
              <tr key={d.id}><th scope="row" className="mono">{d.id}</th><td className="mono">{d.text}</td><td>{viewText.get(d.view) ?? d.view}</td><td>{SOURCE_LABEL[d.source] ?? d.source}</td></tr>
            ))}
          </tbody>
        </Table>
        {sheet.skipped.length > 0 && (
          <>
            <h4 className="section">Not dimensioned</h4>
            <ul className="facts" aria-label="Not dimensioned">{sheet.skipped.map((s) => <li key={s.id}><span className="mono">{s.id}</span>: {s.reason}</li>)}</ul>
          </>
        )}
      </section>
      <section aria-labelledby="sheet-texts" className="sheet__section">
        <h3 id="sheet-texts" className="section">Title block and notes</h3>
        <Table label="Title block">
          <tbody>
            {Object.entries(sheet.title_block).map(([k, v]) => <tr key={k}><th scope="row">{fieldLabel(k)}</th><td className="sheet__text">{v || "—"}</td></tr>)}
            {sheet.title_block_unfilled.filter((k) => !(k in sheet.title_block)).map((k) => <tr key={k}><th scope="row">{fieldLabel(k)}</th><td className="muted">Not filled in</td></tr>)}
          </tbody>
        </Table>
        {sheet.notes.length > 0 && <ol className="facts" aria-label="Notes">{sheet.notes.map((n, i) => <li key={i} className="sheet__text">{n}</li>)}</ol>}
      </section>
    </>
  );
}

/** The drawing of a document: preview, stale flag, warnings, checks and tables. Read only; every role sees it. */
export function DrawingSheet({ projectId, name, revisions, head }: { projectId: string; name: string; revisions: Rev[]; head: string | null }) {
  const [picked, setPicked] = useState("");
  const shown = picked || head || "";
  const sheet = useLoad(() => drawingsApi.sheet(projectId, name, shown || undefined), `sheet:${projectId}:${name}:${shown}`);
  return (
    <section aria-labelledby="sheet-title" className="sheet">
      <div className="sheet__head">
        <h2 id="sheet-title" className="section">Drawing</h2>
        {revisions.length > 1 && (
          <label className="field field--inline"><span>Revision shown</span>
            <select className="input" value={shown} onChange={(e) => setPicked(e.target.value)}>
              {revisions.map((r) => <option key={r.id} value={r.id}>{revisionTag(r.number)}{r.id === head ? " (current)" : ""}</option>)}
            </select>
          </label>
        )}
      </div>
      <Async state={sheet}>{(s) => <SheetBody projectId={projectId} sheet={s} />}</Async>
    </section>
  );
}
