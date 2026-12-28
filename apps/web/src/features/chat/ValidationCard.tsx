import { Fragment } from "react";
import { Card } from "../../components/ui/Card";
import { CheckIcon, CrossIcon, DashIcon, WarnIcon } from "../../components/ui/icons";
import { changesOf } from "../changes/model";
import "../changes/changes.css";
import { checkLabel, formatCheckValue, type ChatItem } from "./model";

type Item = Extract<ChatItem, { kind: "validation" }>;
const RESULT = {
  pass: ["Pass", <CheckIcon key="p" />, "ok"],
  fail: ["Fail", <CrossIcon key="f" />, "bad"],
  warn: ["Warning", <WarnIcon key="w" />, "warn"],
  unmeasured: ["Not measured", <DashIcon key="u" />, "warn"],
} as const;

export function ValidationCard({ item }: { item: Item }) {
  const { report } = item;
  const checks = report.validated.flatMap((v) => v.checks);
  const count = (s: string) => checks.filter((c) => c.status === s).length;
  const warnings = report.change?.status === "applied" ? (report.change.warning_lines ?? []) : [];
  const limits = report.limitations.filter((l) => !warnings.includes(l));
  const summary = [`${count("pass")} of ${checks.length} checks passed`, count("fail") ? `${count("fail")} failed` : "", count("unmeasured") ? `${count("unmeasured")} not measured` : ""]
    .filter(Boolean)
    .join(" · ");
  return (
    <Card className="card card--validation" role="region" aria-label="Validation">
      <h3 className="card__title">Validation</h3>
      {report.change && report.change.change && (
        <p data-testid="change-applied">
          Change {report.change.status}:{" "}
          {changesOf({ change: report.change.change, changes: report.change.changes }).map((c, i) => (
            <Fragment key={`${c.feature_id}.${c.parameter}`}>
              {i > 0 && "; "}<span className="mono">{c.feature_id}.{c.parameter}</span>
              {c.old_mm !== null && <> from <span className="mono">{c.old_mm.toFixed(2)} mm</span></>} to <span className="mono">{c.new_mm.toFixed(2)} mm</span>
            </Fragment>
          ))}
          {report.revision ? <>, saved as revision <span className="mono">r{String(report.revision.number).padStart(4, "0")}</span></> : null}.
        </p>
      )}
      {warnings.length > 0 && (
        <ul className="impact__warnings" aria-label="Warnings about this change">
          {warnings.map((w) => <li key={w}><WarnIcon /> <span><strong>Warning:</strong> {w}</span></li>)}
        </ul>
      )}
      <p className="muted" data-testid="validation-summary">{summary}</p>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Check results">
        <table className="checks">
          <thead>
            <tr><th scope="col">Check</th><th scope="col">Expected</th><th scope="col">Measured</th><th scope="col">Tolerance</th><th scope="col">Result</th></tr>
          </thead>
          <tbody>
            {report.validated.flatMap((v) =>
              v.checks.map((c) => {
                const tol = item.tolerances[c.id];
                const [label, icon, tone] = RESULT[c.status];
                return (
                  <tr key={`${v.source}-${c.id}`}>
                    <th scope="row">{checkLabel(c.id)}</th>
                    <td className="mono">{formatCheckValue(c.expected)}</td>
                    <td className="mono">{formatCheckValue(c.measured)}</td>
                    <td className="mono">{tol ? `±${tol.tolerance}${tol.unit ? ` ${tol.unit}` : ""}` : "—"}</td>
                    <td><span className={`result result--${tone}`}>{icon}{label}</span></td>
                  </tr>
                );
              }),
            )}
          </tbody>
        </table>
      </div>
      {limits.length > 0 && (
        <ul className="limits">{limits.map((l) => <li key={l}>{l}</li>)}</ul>
      )}
      <p className="card__foot muted">Geometric checks only. This does not certify the design.</p>
    </Card>
  );
}
