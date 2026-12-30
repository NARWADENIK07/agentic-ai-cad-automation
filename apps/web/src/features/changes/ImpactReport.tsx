import { Chip } from "../../components/ui/Chip";
import { Details } from "../../components/ui/Details";
import { CheckIcon, CrossIcon, WarnIcon } from "../../components/ui/icons";
import type { ImpactReportData } from "../../services/chat-api";
import { changeLines, downstreamRows, featureRows, geometryRows, holeRows, outcomeLine, warningLines, type FeatureRow } from "./model";
import "./changes.css";

/** The impact of one or several parameter changes, measured on a copy (CONTRACTS C18). Used in the plan card and on the document page. */
export function ImpactReportView({ report }: { report: ImpactReportData }) {
  const failed = report.outcome === "failed";
  const geometry = geometryRows(report);
  const holes = holeRows(report);
  const features = featureRows(report);
  const warnings = warningLines(report);
  const look = features.filter((f) => f.look);
  const fine = features.filter((f) => !f.look);
  const downstream = downstreamRows(report);
  // The features by id repeat the table; everything else that was or was not looked at stays open.
  const named = downstream.filter((d) => d.analyzed && d.is === "features");
  const beyond = downstream.filter((d) => !named.includes(d));
  return (
    <section className="impact" aria-label="Impact report" data-testid="impact-report" data-outcome={report.outcome}>
      {changeLines(report).map((line) => <p key={line} className="impact__change mono" data-testid="impact-change">{line}</p>)}
      <p className={failed ? "impact__outcome impact__outcome--bad" : "impact__outcome"} role={failed ? "alert" : undefined}>
        {failed ? <CrossIcon /> : <CheckIcon />}{outcomeLine(report)}
      </p>

      {warnings.length > 0 && (
        <ul className="impact__warnings" aria-label="Warnings">
          {warnings.map((w) => <li key={w}><WarnIcon /> {w}</li>)}
        </ul>
      )}

      {geometry.length > 0 && (
        <table className="impact__table" aria-label="Geometry before and after">
          <thead><tr><th scope="col">Measured</th><th scope="col">Before</th><th scope="col">After</th></tr></thead>
          <tbody>
            {geometry.map((r) => (
              <tr key={r.label} data-changed={r.changed}><th scope="row">{r.label}</th><td className="mono">{r.before}</td><td className="mono">{r.after}</td></tr>
            ))}
          </tbody>
        </table>
      )}

      <h4 className="card__sub">Features affected</h4>
      <p className="impact__count">{features.length} {features.length === 1 ? "feature" : "features"} affected{look.length > 0 ? `, ${look.length} to look at` : failed || features.length === 0 ? "" : ", no problem found"}.</p>
      {look.length > 0 && <FeatureTable label="Features to look at" rows={look} />}

      {holes.length > 0 && (
        <>
          <h4 className="card__sub">Holes</h4>
          <table className="impact__table" aria-label="Holes before and after">
            <thead><tr><th scope="col">Hole</th><th scope="col">Before</th><th scope="col">After</th><th scope="col">Result</th></tr></thead>
            <tbody>
              {holes.map((h) => (
                <tr key={h.label}><th scope="row">{h.label}</th><td className="mono">{h.before}</td><td className="mono">{h.after}</td><td>{h.note}</td></tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h4 className="card__sub">What else it may touch</h4>
      <ul className="impact__downstream" aria-label="Downstream">
        {beyond.map((d) => (
          <li key={d.kind}>
            <span>{d.kind}</span>
            {d.analyzed ? <Chip tone="neutral">Analyzed</Chip> : <Chip tone="warning" icon={<WarnIcon />}>Not analyzed</Chip>}
            <span className="muted">{d.text}</span>
          </li>
        ))}
      </ul>
      <p className="muted">Geometric measurements on a copy. They say nothing about strength, safety or compliance.</p>
      {(fine.length > 0 || named.length > 0) && (
        <Details>
          {fine.length > 0 && <FeatureTable label="Features without a problem" rows={fine} />}
          {named.map((d) => <p key={d.kind} className="muted">{d.kind} analyzed: <span className="mono">{d.text}</span></p>)}
        </Details>
      )}
    </section>
  );
}

function FeatureTable({ label, rows }: { label: string; rows: FeatureRow[] }) {
  return (
    <table className="impact__table" aria-label={label}>
      <thead><tr><th scope="col">Feature</th><th scope="col">Role</th><th scope="col">State</th><th scope="col">Result</th></tr></thead>
      <tbody>
        {rows.map((f) => (
          <tr key={f.id}>
            <th scope="row" className="mono">{f.id}</th>
            <td>{f.role}</td>
            <td>{f.before} → {f.after}</td>
            <td>{f.bad ? <span className="result result--bad"><CrossIcon />{f.result}</span> : f.result}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
