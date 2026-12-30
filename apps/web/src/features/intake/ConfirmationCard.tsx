import { useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import { WarnIcon } from "../../components/ui/icons";
import type { Decision, DrawingItem, PlateField } from "../../services/intake-api";
import type { ChatItem } from "../chat/model";
import { canAccept, entryUnit, evaluate, FIELD_LABEL, mm, needsUnit, readAs, reasonText, roleOf, ROLES, sizeOf, split, summary, toMm, type Choice, type Draft, type Unit } from "./model";
import { SourceViewer, type Mark } from "./SourceViewer";
import "./intake.css";

type Item = Extract<ChatItem, { kind: "drawing" }>;

interface Props {
  item: Item;
  projectId: string;
  onUnit: (unit: Unit) => void;
  onDecide: (decisions: Decision[]) => void;
  onCancel: () => void;
}

const CHOICE: Record<Choice, string> = { accept: "Confirm", correct: "Edit", reject: "Reject" };
const quantity = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The drawing beside what was read from it (F34). Every value that waits needs its own decision; nothing is confirmed in bulk. */
export function ConfirmationCard({ item, projectId, onUnit, onDecide, onCancel }: Props) {
  const { gate } = item;
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [active, setActive] = useState<string | null>(null);
  const open = item.state === "open";
  const unitFirst = needsUnit(gate);
  const { pending, others } = split(gate);
  const state = evaluate(gate, drafts);
  const numbers = new Map([...pending, ...others].map((i, n) => [i.id, n + 1]));
  const marked = gate.places_shown !== false;
  const marks: Mark[] = marked
    ? [...pending, ...others].filter((i) => i.w > 0 && i.h > 0 && i.page === 1).map((i) => ({ id: i.id, number: numbers.get(i.id)!, waits: pending.includes(i), text: i.raw_text, x: i.x, y: i.y, w: i.w, h: i.h }))
    : [];
  const change = (id: string, next: Draft) => setDrafts((d) => ({ ...d, [id]: { ...d[id], ...next } }));
  const pick = (id: string) => {
    setActive(id);
    const row = document.getElementById(`${item.id}-${id}`);
    row?.closest("details")?.setAttribute("open", "");
    row?.scrollIntoView?.({ block: "nearest" });
  };

  if (item.state === "cancelled") return <Card className="card" role="group" aria-label="Values from the drawing"><p className="muted">Cancelled by you.</p></Card>;
  if (item.state === "sent" && item.sent) {
    return (
      <Card className="card" role="group" aria-label="Values from the drawing">
        <h3 className="card__title">Values from {gate.source.name}</h3>
        <ul className="limits">{summary(gate, item.sent).map((line) => <li key={line}>{line}</li>)}</ul>
      </Card>
    );
  }

  const row = (i: DrawingItem, waits: boolean) => (
    <ValueRow key={i.id} id={`${item.id}-${i.id}`} item={i} number={numbers.get(i.id)!} waits={waits} unit={entryUnit(gate)} draft={drafts[i.id]} active={active === i.id} disabled={!open} onFocus={() => setActive(i.id)} onChange={(d) => change(i.id, d)} />
  );

  return (
    <Card className="card card--intake" role="group" aria-label="Values from the drawing">
      <header>
        <h3 className="card__title">Check the values from {gate.source.name}</h3>
        <p className="muted">They were read by software. Compare each one with the drawing before it is used.</p>
      </header>
      {gate.notice && <p role="alert" className="intake__notice"><WarnIcon /> {gate.notice}</p>}
      <div className="intake">
        <div className="intake__source">
          {item.drawingId && !item.deleted
            ? <SourceViewer projectId={projectId} drawingId={item.drawingId} name={gate.source.name} pages={gate.source.pages} marks={marks} active={active} onPick={pick} />
            : <p className="note">The original drawing is not available here. Check the values against your own copy.</p>}
          {!marked && <p className="muted">The places of the values cannot be marked on this page.</p>}
        </div>
        <div className="intake__values">
          {unitFirst ? (
            <fieldset className="ask" disabled={!open}>
              <legend>The drawing does not say its unit. Which unit are its dimensions in?</legend>
              <span className="ask__need">Needed to continue</span>
              <div className="card__actions">
                <Button onClick={() => onUnit("mm")}>Millimetres (mm)</Button>
                <Button onClick={() => onUnit("in")}>Inches (in)</Button>
              </div>
            </fieldset>
          ) : (
            <>
              <h4 className="card__sub">{pending.length === 0 ? "No value needs a decision" : `${quantity(pending.length, "value needs", "values need")} your decision`}</h4>
              <ul className="values">{pending.map((i) => row(i, true))}</ul>
              {others.length > 0 && (
                <details className="intake__others">
                  <summary><span>Other values read ({others.length}), {others.some((i) => drafts[i.id]?.field) ? "used only where you say so" : "not used"}: {others.map(readAs).join(", ")}</span></summary>
                  <p className="muted">They are not used unless you say what they are. Anything still missing is asked afterwards.</p>
                  <ul className="values">{others.map((i) => row(i, false))}</ul>
                </details>
              )}
            </>
          )}
        </div>
      </div>
      {state.duplicates.map((d) => (
        <p key={d.field} role="alert" className="intake__notice"><WarnIcon /> {FIELD_LABEL[d.field]} has two different values: {d.texts.map((t) => `“${t}”`).join(" and ")}. Keep one.</p>
      ))}
      {!unitFirst && state.undecided > 0 && <p className="muted" id={`${item.id}-hint`}>{quantity(state.undecided, "value still needs", "values still need")} a decision.</p>}
      <div className="card__actions">
        {!unitFirst && <Button variant="primary" disabled={!open || !state.canSend} aria-describedby={state.undecided > 0 ? `${item.id}-hint` : undefined} onClick={() => onDecide(state.decisions)}>Continue</Button>}
        <Button variant="ghost" disabled={!open} onClick={onCancel}>Cancel request</Button>
      </div>
    </Card>
  );
}

function ValueRow({ id, item, number, waits, unit, draft, active, disabled, onFocus, onChange }: {
  id: string;
  item: DrawingItem;
  number: number;
  waits: boolean;
  unit: Unit;
  draft: Draft | undefined;
  active: boolean;
  disabled: boolean;
  onFocus: () => void;
  onChange: (next: Draft) => void;
}) {
  const roles = ROLES[item.kind];
  const role = roleOf(item, draft);
  const typed = (draft?.value ?? "").trim();
  const bad = draft?.choice === "correct" && typed !== "" && toMm(typed, unit) === null;
  const read = item.value_mm === null ? "no value" : sizeOf(item, item.value_mm);
  const choices: Choice[] = canAccept(item) ? ["accept", "correct", "reject"] : ["correct", "reject"];
  const reasons = item.reasons.filter((r) => r !== "user_corrected");
  return (
    <li id={id} className={`value ${active ? "value--active" : ""}`} onFocus={onFocus} onClick={onFocus}>
      <fieldset disabled={disabled}>
        <legend>
          <span className="value__number">{number}</span>
          <span>{role ? FIELD_LABEL[role] : "Not used yet"}</span>
          <span className="mono value__read">{read}</span>
        </legend>
        <p className="muted">
          Read as <span className="mono">“{item.raw_text}”</span>
          {item.count ? `, ${item.count} times` : ""} · {item.source === "ocr" ? `${Math.round(item.confidence * 100)}% sure of the characters` : "text in the PDF"}
        </p>
        {waits && (item.status !== "ok" || reasons.length > 0) && (
          <p>
            <Chip tone={item.status === "ok" ? "neutral" : "warning"} icon={item.status === "ok" ? undefined : <WarnIcon />}>{item.status === "conflict" ? "Conflict" : item.status === "uncertain" ? "Uncertain" : "Check"}</Chip>{" "}
            <span className="muted">{reasons.map(reasonText).join(". ")}.</span>
          </p>
        )}
        {item.candidates.length > 0 && <p className="muted">Could be: {item.candidates.map((c) => `${c.kind ?? "value"}${typeof c.value_mm === "number" ? ` ${mm(c.value_mm)}` : ""}`).join(", or ")}.</p>}
        {waits && (
          <div className="value__choices" role="radiogroup" aria-label={`Decision about value ${number}`}>
            {choices.map((c) => (
              <label key={c}><input type="radio" name={id} checked={draft?.choice === c} onChange={() => onChange({ choice: c })} /> {CHOICE[c]}</label>
            ))}
          </div>
        )}
        {draft?.choice === "correct" && (
          <label className="field">
            <span>Right value ({unit})</span>
            <input className="ask__input mono" inputMode="decimal" autoComplete="off" value={draft.value ?? ""} aria-invalid={bad || undefined} onChange={(e) => onChange({ value: e.target.value })} />
            {bad && <small className="value__bad">Enter one positive number, for example 12.5.</small>}
            {unit === "in" && toMm(typed, unit) !== null && <small className="muted">= {mm(toMm(typed, unit)!)}</small>}
          </label>
        )}
        {roles.length > 0 && draft?.choice !== "reject" && (waits || canAccept(item)) && (
          <label className="field">
            <span>Used as</span>
            <select className="ask__input" value={role ?? ""} onChange={(e) => onChange({ field: (e.target.value || undefined) as PlateField | undefined })}>
              {item.field === null && <option value="">Not used</option>}
              {roles.map((f) => <option key={f} value={f}>{FIELD_LABEL[f]}</option>)}
            </select>
          </label>
        )}
      </fieldset>
    </li>
  );
}
