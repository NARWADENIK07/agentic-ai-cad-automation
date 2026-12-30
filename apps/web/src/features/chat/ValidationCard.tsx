import { Fragment } from "react";
import { Card } from "../../components/ui/Card";
import { WarnIcon } from "../../components/ui/icons";
import { changesOf } from "../changes/model";
import "../changes/changes.css";
import { CheckLines, checksSummary, NO_CERTIFICATE } from "./checks";
import type { ChatItem } from "./model";

type Item = Extract<ChatItem, { kind: "validation" }>;

/** The result of the checks in words: what changed, warnings, one line per check, limits. The full table is in the Checks tab (F59). */
export function ValidationCard({ item }: { item: Item }) {
  const { report } = item;
  const warnings = report.change?.status === "applied" ? (report.change.warning_lines ?? []) : [];
  const limits = report.limitations.filter((l) => !warnings.includes(l));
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
      <p className="muted" data-testid="validation-summary">{checksSummary(report.validated)}</p>
      <CheckLines validated={report.validated} tolerances={item.tolerances} />
      {limits.length > 0 && (
        <ul className="limits">{limits.map((l) => <li key={l}>{l}</li>)}</ul>
      )}
      <p className="card__foot muted">{NO_CERTIFICATE}</p>
    </Card>
  );
}
