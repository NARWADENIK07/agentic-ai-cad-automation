/** The plan of a workflow run in words (F59, D-101). Values, assumed values, limits and reasons are never folded; codes are. */
import { useState, type ReactNode } from "react";
import { Chip } from "../../components/ui/Chip";
import { Details } from "../../components/ui/Details";
import { WarnIcon } from "../../components/ui/icons";
import type { Plan, Policy } from "../../services/chat-api";
import { RISK_LABEL, assumedIds, canApprove, paramLines, provenance } from "../chat/model";
import { valuesLeftOut } from "../chat/step-values";
import { exactQuantity } from "./model";

interface Props {
  plan: Plan;
  planHash: string;
  policy?: Policy | null;
  /** Given: every assumed value gets a tick, and the buttons learn whether all are ticked (`ready`). */
  actions?: (ready: boolean) => ReactNode;
}

/** Give it a `key` with the plan hash: ticks belong to one plan only. */
export function PlanReview({ plan, planHash, policy, actions }: Props) {
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set());
  const toggle = (id: string) => setTicked((s) => { const next = new Set(s); if (!next.delete(id)) next.add(id); return next; });
  const ready = canApprove(plan, ticked);
  const reasons = policy?.reasons ?? [];
  const unsaid = plan.assumptions.filter((a) => !reasons.some((r) => r.includes(a)));
  return (
    <>
      <p>{plan.summary}</p>
      <p className="muted">Document <span className="mono">{plan.document_name}</span> · {RISK_LABEL[plan.risk] ?? `Risk: ${String(plan.risk)}`}</p>
      <h2 className="card__sub">Values</h2>
      <ul className="params-list" aria-label="Values">
        {plan.parameters.map((p) => {
          const { assumed, label } = provenance(p);
          const value = exactQuantity(p.value, p.unit);
          return (
            <li key={p.id} className={assumed ? "param param--assumed" : "param"}>
              <span className="param__name">{p.name}</span>
              <span className="mono param__value">{value}</span>
              {/* Who approves may be another person than who typed the value, so not "You specified". */}
              <Chip tone={assumed ? "warning" : "neutral"} icon={assumed ? <WarnIcon /> : undefined}>{assumed || p.source !== "user" ? label : "Given for this run"}</Chip>
              {assumed && actions && <label className="param__confirm"><input type="checkbox" checked={ticked.has(p.id)} onChange={() => toggle(p.id)} />Confirm {p.name.toLowerCase()} {value}</label>}
            </li>
          );
        })}
      </ul>
      <h2 className="card__sub">Steps</h2>
      <ol className="ops">
        {plan.steps.map((s) => {
          const left = valuesLeftOut(s, plan.steps);
          return <li key={s.operation_id}><div>{s.description}</div>{left.length > 0 && <ul className="step-values">{left.map((v) => <li key={v}>{v}</li>)}</ul>}</li>;
        })}
      </ol>
      {unsaid.length > 0 && <><h2 className="card__sub">Assumptions</h2><ul className="limits">{unsaid.map((a) => <li key={a}>{a}</li>)}</ul></>}
      {plan.limitations.length > 0 && <><h2 className="card__sub">Limits</h2><ul className="limits">{plan.limitations.map((l) => <li key={l}>{l}</li>)}</ul></>}
      {reasons.length > 0 && <><h2 className="card__sub">Approval needed because</h2><ul className="limits">{reasons.map((r) => <li key={r}>{r}</li>)}</ul></>}
      <Details>
        <p className="mono muted">Plan {planHash}</p>
        <ol className="ops">{plan.steps.map((s) => <li key={s.operation_id}><div className="mono muted">{s.operation}{s.translation !== "native" ? ` · ${s.translation}` : ""}</div><ul className="mono params">{paramLines(s.params).map((l) => <li key={l}>{l}</li>)}</ul></li>)}</ol>
      </Details>
      {actions && !ready && <p className="muted" id="confirm-hint">Confirm the assumed {assumedIds(plan).length === 1 ? "value" : "values"} to approve.</p>}
      {actions?.(ready)}
    </>
  );
}
