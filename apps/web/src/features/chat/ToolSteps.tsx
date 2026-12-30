import { useId, useState } from "react";
import { Details } from "../../components/ui/Details";
import { ChevronIcon, CheckIcon, CrossIcon, DashIcon } from "../../components/ui/icons";
import { durationSeconds, failedStep, stepsSummary, type ChatItem } from "./model";

type Item = Extract<ChatItem, { kind: "steps" }>;
const STATUS = { done: ["Done", <CheckIcon key="d" />], failed: ["Failed", <CrossIcon key="f" />], not_run: ["Not run", <DashIcon key="n" />] } as const;

/** One collapsed line (chevron, summary, duration) that expands to the timeline of what ran. A failed step is named while it is closed (F59, rule 3). */
export function ToolSteps({ item }: { item: Item }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const secs = durationSeconds(item.startedAt, item.endedAt);
  const failed = failedStep(item.operations);
  const steps = item.operations.length > 0;
  const meta = [steps ? "" : `${item.nodes.length} ${item.nodes.length === 1 ? "step" : "steps"}`, secs === null ? "" : `${secs.toFixed(1)} s`].filter(Boolean).join(" · ");
  return (
    <div className="steps" data-live={item.live || undefined}>
      <button type="button" className="steps__head" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>
        <span className={`steps__chev ${open ? "steps__chev--open" : ""}`}><ChevronIcon /></span>
        <span className="steps__summary">{stepsSummary(item)}</span>
        {meta && <span className="steps__meta muted">{meta}</span>}
      </button>
      {failed && <p className="steps__failed"><CrossIcon /> <span>{failed}</span></p>}
      {open && (
        <div id={id} className="steps__body">
          <ol className="steps__list">
            {steps
              ? item.operations.map((o) => (
                  <li key={o.step} className={`steps__op steps__op--${o.status}`}>
                    <span className="steps__icon" title={STATUS[o.status][0]}>
                      {STATUS[o.status][1]}
                      <span className="sr-only">{STATUS[o.status][0]}. </span>
                    </span>
                    <div>
                      <div>{o.description}</div>
                      {o.values.length > 0 && <ul className="step-values">{o.values.map((v) => <li key={v}>{v}</li>)}</ul>}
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
          {steps && (
            <Details>
              <ol className="ops">
                {item.operations.map((o) => (
                  <li key={o.step}>
                    <div className="mono muted">{o.operation}{o.attempts > 1 ? ` · ${o.attempts} attempts` : ""}</div>
                    {o.params.length > 0 && <ul className="mono params">{o.params.map((p) => <li key={p}>{p}</li>)}</ul>}
                  </li>
                ))}
              </ol>
            </Details>
          )}
        </div>
      )}
    </div>
  );
}
