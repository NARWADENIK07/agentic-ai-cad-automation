/** Tables and warnings used by the drawing page and its export (F33). */
import { Details } from "../../components/ui/Details";
import { CheckIcon, CrossIcon, DashIcon, WarnIcon } from "../../components/ui/icons";
import type { Sheet, SheetCheck } from "../../services/drawings-api";
import { splitIds, valueText } from "./model";
import { checkName, warningTopic } from "./names";

const STATUS: Record<string, [string, React.ReactNode]> = {
  pass: ["Pass", <CheckIcon key="p" />],
  fail: ["Fail", <CrossIcon key="f" />],
  warn: ["Warning", <WarnIcon key="w" />],
  unmeasured: ["Not measured", <DashIcon key="u" />],
};

/** A table that scrolls sideways on a narrow screen, also with the arrow keys. */
export function Table({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="sheet__scroll" role="group" aria-label={`${label}, scrolls sideways`} tabIndex={0}>
      <table className="table" aria-label={label}>{children}</table>
    </div>
  );
}

/** A plain name, or the id itself when there is none: what the app does not know is never hidden. */
export const Named = ({ id, name }: { id: string; name: string | null }) => (name ? <span>{name}</span> : <span className="mono">{id}</span>);

/** The ids behind the plain names of a table, on request. */
export function IdList({ ids, nameOf }: { ids: string[]; nameOf: (id: string) => string | null }) {
  const known = ids.filter((id) => nameOf(id));
  if (known.length === 0) return null;
  return <Details><ul className="facts sheet__ids">{known.map((id) => <li key={id}>{nameOf(id)}: <span className="mono">{id}</span></li>)}</ul></Details>;
}

export function ChecksTable({ label, checks }: { label: string; checks: SheetCheck[] }) {
  return (
    <>
    <Table label={label}>
      <thead><tr><th scope="col">Result</th><th scope="col">Check</th><th scope="col">Expected</th><th scope="col">Measured</th></tr></thead>
      <tbody>
        {checks.map((c) => {
          const [text, icon] = STATUS[c.status] ?? [c.status, null];
          return (
            <tr key={c.id}>
              <td><span className="status">{icon}{text}</span></td>
              <th scope="row"><Named id={c.id} name={checkName(c.id)} />{c.message && <p className="muted">{c.message}</p>}</th>
              <td className="mono">{valueText(c.expected, c.unit)}</td>
              <td className="mono">{valueText(c.measured, c.unit)}</td>
            </tr>
          );
        })}
      </tbody>
    </Table>
    <IdList ids={checks.map((c) => c.id)} nameOf={checkName} />
    </>
  );
}

function Message({ text: message }: { text: string }) {
  const { text, ids } = splitIds(message);
  return <><p>{text}</p>{ids && <details><summary>Show ids</summary><p className="mono sheet__ids">{ids}</p></details>}</>;
}

/** Every warning with its whole message, never folded away. Only a long list of ids at its end and the code of a known warning are behind a line to open. */
export function Warnings({ warnings, label = "Warnings", none }: { warnings: Sheet["warnings"]; label?: string; none?: string }) {
  if (warnings.length === 0) return <p className="muted" data-testid={none ? "no-export-warnings" : "no-warnings"}>{none ?? "No warnings."}</p>;
  return (
    <ul className="plain-list" aria-label={label}>
      {warnings.map((w, i) => {
        const topic = warningTopic(w.code);
        return (
          <li key={`${w.code}-${i}`} className="note sheet__warning">
            <span className="status"><WarnIcon /><strong>Warning</strong> <Named id={w.code} name={topic} /></span>
            <Message text={w.message} />
            {topic && <Details><p className="mono sheet__ids">{w.code}</p></Details>}
          </li>
        );
      })}
    </ul>
  );
}
