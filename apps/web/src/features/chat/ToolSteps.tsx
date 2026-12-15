import { useId, useState } from "react";
import { ChevronIcon, CheckIcon, CrossIcon, DashIcon } from "../../components/ui/icons";
import { durationSeconds, stepsSummary, type ChatItem } from "./model";

type Item = Extract<ChatItem, { kind: "steps" }>;
const STATUS = { done: ["Done", <CheckIcon key="d" />], failed: ["Failed", <CrossIcon key="f" />], not_run: ["Not run", <DashIcon key="n" />] } as const;

/** One collapsed line (chevron, summary, step count, duration) that expands to the timeline of what ran. */
export function ToolSteps({ item }: { item: Item }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const secs = durationSeconds(item.startedAt, item.endedAt);
  const count = item.operations.length || item.nodes.length;
  return (
    <div className="steps" data-live={item.live || undefined}>
      <button type="button" className="steps__head" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>
        <span className={`steps__chev ${open ? "steps__chev--open" : ""}`}><ChevronIcon /></span>
        <span className="steps__summary">{stepsSummary(item)}</span>
        <span className="steps__meta muted">
          {count} {count === 1 ? "step" : "steps"}
          {secs !== null && ` · ${secs.toFixed(1)} s`}
        </span>
      </button>
      {open && (
        <ol id={id} className="steps__list">
          {item.operations.length > 0
            ? item.operations.map((o) => (
                <li key={o.step} className={`steps__op steps__op--${o.status}`}>
                  <span className="steps__icon" title={STATUS[o.status][0]}>
                    {STATUS[o.status][1]}
                    <span className="sr-only">{STATUS[o.status][0]}. </span>
                  </span>
                  <div>
                    <div>{o.description}</div>
                    <div className="mono muted">{o.operation}{o.attempts > 1 ? ` · ${o.attempts} attempts` : ""}</div>
                    {o.params.length > 0 && <ul className="mono params">{o.params.map((p) => <li key={p}>{p}</li>)}</ul>}
                  </div>
                </li>
              ))
            : item.nodes.map((n) => (
                <li key={`${n.key}-${n.label}`} className="steps__op steps__op--done">
                  <span className="steps__icon"><CheckIcon /><span className="sr-only">Done. </span></span>
                  <div>{n.label}</div>
                </li>
              ))}
        </ol>
      )}
    </div>
  );
}
