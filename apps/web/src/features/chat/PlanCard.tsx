import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import { Details } from "../../components/ui/Details";
import { Dialog } from "../../components/ui/Dialog";
import { WarnIcon } from "../../components/ui/icons";
import { ImpactReportView } from "../changes/ImpactReport";
import { changesOf } from "../changes/model";
import { RISK_LABEL, dependsOn, editable, formatQuantity, isWholePart, paramLines, provenance, requiredTicks, shownValue, type ChatItem } from "./model";
import { valuesLeftOut } from "./step-values";

type Item = Extract<ChatItem, { kind: "plan" }>;
const DECISION = { pending: "", approved: "Approved by you", rejected: "Rejected by you", edited: "Replaced by an edited plan" } as const;

interface Props {
  item: Item;
  onApprove: () => void;
  onReject: () => void;
  onEdit: (answers: Record<string, string>) => void;
}

/** Values with their source, the steps in words, risk, and the three decisions. Approve waits for every assumed value to be confirmed; in a whole part (F39) for a tick at each sentence of an assumption. Only names, ids and repeated values are behind "Show details" (F59, rule 3). */
export function PlanCard({ item, onApprove, onReject, onEdit }: Props) {
  const { plan, policy } = item.approval;
  const [confirmed, setConfirmed] = useState<ReadonlySet<string>>(new Set());
  const [typing, setTyping] = useState(false);
  const [editing, setEditing] = useState(false);
  const pending = item.decision === "pending";
  const whole = isWholePart(plan);
  const ticks = requiredTicks(plan);
  const ok = ticks.every((id) => confirmed.has(id));
  const bySentence = whole && plan.assumptions.length > 0;
  const highRisk = Boolean(policy?.explicit_confirmation) || plan.risk === "high";
  const toggle = (id: string) =>
    setConfirmed((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <Card className="card card--plan" role="region" aria-label="Plan">
      <header className="card__head">
        <h3 className="card__title">Plan</h3>
        <Chip tone={plan.risk === "low" || plan.risk === "read" ? "neutral" : "warning"}>{RISK_LABEL[plan.risk] ?? `Risk: ${String(plan.risk)}`}</Chip>
      </header>
      {item.proposedBy && <p data-testid="proposed-by"><Chip tone="warning" icon={<WarnIcon />}>Proposed by assistant: {item.proposedBy}</Chip></p>}
      <p className="prose">{plan.summary}</p>
      <p className="muted">Document <span className="mono">{plan.document_name}</span></p>
      {item.drawing && <p className="muted" data-testid="plan-drawing">From the drawing {item.drawing.name}{item.drawing.deleted ? " (original deleted)" : ""}</p>}

      <h4 className="card__sub">Values</h4>
      <ul className="params-list">
        {plan.parameters.map((p) => {
          const prov = provenance(p, Boolean(item.drawing));
          return (
            <li key={p.id} className={prov.assumed ? "param param--assumed" : "param"}>
              <span className="param__name">{p.name}</span>
              <span className="mono param__value">{shownValue(p)}</span>
              <Chip tone={prov.tone} icon={prov.assumed ? <WarnIcon /> : undefined}>{prov.label}</Chip>
              {prov.assumed && pending && !bySentence && (
                <label className="param__confirm">
                  <input type="checkbox" checked={confirmed.has(p.id)} onChange={() => toggle(p.id)} />
                  Confirm {p.name.toLowerCase()} {formatQuantity(p.value, p.unit)}
                </label>
              )}
            </li>
          );
        })}
      </ul>

      {plan.change ? (
        <>
          <h4 className="card__sub">Impact on the current revision</h4>
          <ImpactReportView report={plan.change.report} />
        </>
      ) : (
        <>
          <h4 className="card__sub">Steps</h4>
          <ol className="ops">
            {plan.steps.map((s) => {
              const left = valuesLeftOut(s, plan.steps);
              return (
                <li key={s.operation_id}>
                  <div>{s.description}</div>
                  {left.length > 0 && <ul className="step-values">{left.map((v) => <li key={v}>{v}</li>)}</ul>}
                </li>
              );
            })}
          </ol>
          <Details>
            <ol className="ops">
              {plan.steps.map((s) => {
                const deps = dependsOn(s, plan.steps);
                return (
                  <li key={s.operation_id}>
                    <div className="mono muted">{s.operation}{s.translation !== "native" ? ` · ${s.translation}` : ""}{deps.length ? ` · depends on ${deps.join(", ")}` : ""}</div>
                    <ul className="mono params">{paramLines(s.params).map((l) => <li key={l}>{l}</li>)}</ul>
                  </li>
                );
              })}
            </ol>
          </Details>
        </>
      )}

      {whole && plan.conventions && plan.conventions.length > 0 && (<><h4 className="card__sub">Conventions</h4><ul className="limits">{plan.conventions.map((c) => <li key={c}>{c}</li>)}</ul></>)}
      {whole && plan.expected_outputs.length > 0 && (<><h4 className="card__sub">Expected after the build</h4><ul className="limits">{plan.expected_outputs.map((e) => <li key={e}>{e}</li>)}</ul></>)}
      {bySentence && pending && (
        <>
          <h4 className="card__sub">Assumptions</h4>
          <ul className="params-list">
            {plan.assumptions.map((a, i) => (
              <li key={ticks[i]} className="param param--assumed">
                <label className="param__confirm">
                  <input type="checkbox" checked={confirmed.has(ticks[i]!)} onChange={() => toggle(ticks[i]!)} />
                  {a}
                </label>
              </li>
            ))}
          </ul>
          <p className="muted">If an assumption is wrong, reject the plan and state it in a new request.</p>
        </>
      )}
      {plan.assumptions.length > 0 && !(bySentence && pending) && (<><h4 className="card__sub">Assumptions</h4><ul className="limits">{plan.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></>)}
      {plan.limitations.length > 0 && (<><h4 className="card__sub">Limits</h4><ul className="limits">{plan.limitations.map((a) => <li key={a}>{a}</li>)}</ul></>)}
      {!whole && plan.risk !== "low" && plan.risk !== "read" && plan.expected_outputs.length > 0 && (
        <><h4 className="card__sub">What will change</h4><ul className="limits">{plan.expected_outputs.map((a) => <li key={a}>{a}</li>)}</ul></>
      )}
      {policy && policy.reasons.length > 0 && <p className="muted">Approval needed: {policy.reasons.join(" ")}</p>}

      {pending ? (
        <>
          {!ok && <p className="muted" id={`${item.id}-hint`}>{bySentence ? "Tick every assumption to approve." : `Confirm the assumed ${ticks.length === 1 ? "value" : "values"} to approve.`}</p>}
          <div className="card__actions">
            <Button variant="primary" disabled={!ok} aria-describedby={ok ? undefined : `${item.id}-hint`} onClick={() => (highRisk ? setTyping(true) : onApprove())}>Approve and run</Button>
            <Button onClick={() => setEditing(true)}>Edit</Button>
            <Button variant="ghost" onClick={onReject}>Reject</Button>
          </div>
        </>
      ) : (
        <p className="muted" data-testid="plan-decision">{DECISION[item.decision]}</p>
      )}

      <ConfirmByName open={typing} name={plan.document_name} onClose={() => setTyping(false)} onConfirm={() => { setTyping(false); onApprove(); }} />
      <EditPlan open={editing} item={item} onClose={() => setEditing(false)} onSubmit={(a) => { setEditing(false); onEdit(a); }} />
    </Card>
  );
}

/** High-risk approval: the user types the document name (DESIGN_SYSTEM section 6). */
export function ConfirmByName({ open, name, onClose, onConfirm }: { open: boolean; name: string; onClose: () => void; onConfirm: () => void }) {
  const [typed, setTyped] = useState("");
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Confirm this high-risk plan"
      description={`This plan can overwrite or change work that is hard to undo. Type ${name} to approve it.`}
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={typed !== name} onClick={onConfirm}>Approve and run</Button>
        </>
      }
    >
      <label className="field">
        <span>Document name</span>
        <input className="ask__input mono" autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
      </label>
    </Dialog>
  );
}

/** Edit sends only the values that changed, keyed by parameter id; the agent re-checks them and plans again. */
function EditPlan({ open, item, onClose, onSubmit }: { open: boolean; item: Item; onClose: () => void; onSubmit: (a: Record<string, string>) => void }) {
  const params = editable(item.approval.plan);
  if (item.approval.plan.change) return <EditChange open={open} item={item} onClose={onClose} onSubmit={onSubmit} />;
  const original = (p: (typeof params)[number]) => (p.value === null ? (p.text ?? "") : `${p.value} ${p.unit}`.trim());
  const [values, setValues] = useState<Record<string, string>>({});
  const typed = (id: string) => (values[id] ?? "").trim();
  const changed = Object.fromEntries(params.filter((p) => typed(p.id) !== "" && typed(p.id) !== original(p)).map((p) => [p.id, typed(p.id)]));
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Edit values"
      description="Change a value with its unit. The agent checks it and builds a new plan for you to approve."
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={Object.keys(changed).length === 0} onClick={() => onSubmit(changed)}>Build new plan</Button>
        </>
      }
    >
      <div className="edit-grid">
        {params.map((p) => (
          <label key={p.id} className="field">
            <span>{p.name}</span>
            <input className="ask__input mono" value={values[p.id] ?? original(p)} onChange={(e) => setValues((s) => ({ ...s, [p.id]: e.target.value }))} autoComplete="off" />
          </label>
        ))}
      </div>
    </Dialog>
  );
}

/** The new values of a change plan, one field per change. The agent runs the impact analysis again with all of them. */
function EditChange({ open, item, onClose, onSubmit }: { open: boolean; item: Item; onClose: () => void; onSubmit: (a: Record<string, string>) => void }) {
  const changes = changesOf(item.approval.plan.change!.report);
  const original = changes.map((c) => `${c.new_mm.toFixed(2)} mm`);
  const [values, setValues] = useState(original);
  const typed = values.map((v) => v.trim());
  // Same names as the agent's questions: `new_value`, or `new_value_1`, `new_value_2` ... in the order of the report.
  const field = (i: number) => (changes.length === 1 ? "new_value" : `new_value_${i + 1}`);
  const edited = Object.fromEntries(typed.flatMap((v, i) => (v === original[i] ? [] : [[field(i), v]])));
  const several = changes.length > 1;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={several ? "Edit the new values" : "Edit the new value"}
      description="Enter another value with its unit. The impact is measured again on a copy and you approve the new result."
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={typed.includes("") || Object.keys(edited).length === 0} onClick={() => onSubmit(edited)}>Measure again</Button>
        </>
      }
    >
      {changes.map((c, i) => (
        <label key={field(i)} className="field">
          <span>New value of {c.feature_id}.{c.parameter}</span>
          <input className="ask__input mono" value={values[i]} onChange={(e) => setValues((old) => old.map((v, k) => (k === i ? e.target.value : v)))} autoComplete="off" />
        </label>
      ))}
    </Dialog>
  );
}
