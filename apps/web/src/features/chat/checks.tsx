import type { Check, Validation } from "../../services/chat-api";
import { CheckIcon, CrossIcon, DashIcon, WarnIcon } from "../../components/ui/icons";
import { checkLabel, formatCheckValue, type tolerancesOf } from "./model";

export const NO_CERTIFICATE = "Geometric checks only. This does not certify the design.";
type Tolerances = ReturnType<typeof tolerancesOf>;

const RESULT = {
  pass: ["Pass", <CheckIcon key="p" />, "ok"],
  fail: ["Fail", <CrossIcon key="f" />, "bad"],
  warn: ["Warning", <WarnIcon key="w" />, "warn"],
  unmeasured: ["Not measured", <DashIcon key="u" />, "warn"],
} as const;

const all = (validated: Validation[]) => validated.flatMap((v) => v.checks.map((c) => ({ ...c, key: `${v.source}-${c.id}` })));
const tolerance = (c: Check, tolerances: Tolerances): string | null => {
  const t = tolerances[c.id];
  return t ? `±${t.tolerance}${t.unit && t.unit !== "count" ? ` ${t.unit}` : ""}` : null;
};

/** `2 of 5 checks passed · 1 failed · 1 with a warning · 1 not measured`. */
export function checksSummary(validated: Validation[]): string {
  const checks = all(validated);
  const count = (s: Check["status"]) => checks.filter((c) => c.status === s).length;
  const rest = ([["fail", "failed"], ["warn", "with a warning"], ["unmeasured", "not measured"]] as const).filter(([s]) => count(s) > 0).map(([s, word]) => `${count(s)} ${word}`);
  return [`${count("pass")} of ${checks.length} checks passed`, ...rest].join(" · ");
}

function Result({ status }: { status: Check["status"] }) {
  const [label, icon, tone] = RESULT[status];
  return <span className={`result result--${tone}`}>{icon}<span>{label}</span></span>;
}

const ORDER = ["fail", "warn", "unmeasured", "pass"];

/** One line per check for the chat, problems first. Every value stays readable without a click (F59, rule 3). */
export function CheckLines({ validated, tolerances }: { validated: Validation[]; tolerances: Tolerances }) {
  const checks = all(validated).sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status));
  return (
    <ul className="check-lines" aria-label="Check results">
      {checks.map((c) => {
        const tol = tolerance(c, tolerances);
        const values = [`expected ${formatCheckValue(c.expected)}`, c.status === "unmeasured" ? "" : `measured ${formatCheckValue(c.measured)}`, tol ? `tolerance ${tol}` : ""].filter(Boolean).join(", ");
        return (
          <li key={c.key}>
            <strong>{checkLabel(c.id)}</strong>
            <span className="mono">{values}</span>
            <Result status={c.status} />
          </li>
        );
      })}
    </ul>
  );
}

/** The full table, once: the Checks tab. On a narrow screen each row becomes a small block with the column names. */
export function ChecksTable({ validated, tolerances }: { validated: Validation[]; tolerances: Tolerances }) {
  return (
    <table className="checks" aria-label="Check results">
      <thead><tr><th scope="col">Check</th><th scope="col">Expected</th><th scope="col">Measured</th><th scope="col">Tolerance</th><th scope="col">Result</th></tr></thead>
      <tbody>
        {all(validated).map((c) => (
          <tr key={c.key}>
            <th scope="row">{checkLabel(c.id)}</th>
            <td className="mono" data-label="Expected">{formatCheckValue(c.expected)}</td>
            <td className="mono" data-label="Measured">{formatCheckValue(c.measured)}</td>
            <td className="mono" data-label="Tolerance">{tolerance(c, tolerances) ?? "—"}</td>
            <td data-label="Result"><Result status={c.status} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
