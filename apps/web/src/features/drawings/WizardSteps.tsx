import { Button } from "../../components/ui/Button";
import { WarnIcon } from "../../components/ui/icons";
import type { Rev } from "../../services/admin-api";
import type { DrawingOptions, Proposal, Standard } from "../../services/drawing-create-api";
import { revisionTag } from "../artifacts/model";
import { PROJECTION_LABEL, fieldLabel } from "./model";
import { DIRECTIONS, NOT_SPECIFIED, askedFields, blockedBy, extraProposals, hiddenProposal, holeWarning, oneLine, projectionOf, proposalKey, sentence, showsHidden, sizeText, summaryRows, viewReason, type Direction, type Form } from "./wizard-model";

export interface StepProps {
  form: Form;
  set: (change: Partial<Form>) => void;
  options: DrawingOptions;
  errors: Record<string, string>;
}

const errorId = (id: string) => `err-${id.replace(/[^a-z0-9]+/gi, "-")}`;
const inputId = (id: string) => `in-${id.replace(/[^a-z0-9]+/gi, "-")}`;

/** The attributes that tie a field to its error. */
const tied = (id: string, errors: Record<string, string>) => ({ id: inputId(id), "aria-invalid": errors[id] ? true : undefined, "aria-describedby": errors[id] ? errorId(id) : undefined });
/** A labelled field with its error below. The error is outside the label, so it is read as the description only. */
function Field({ id, label, errors, children }: { id: string; label: string; errors: Record<string, string>; children: React.ReactNode }) {
  return <div className="field wizard__field"><label htmlFor={inputId(id)}>{label}</label>{children}<FieldError id={id} errors={errors} /></div>;
}
function FieldError({ id, errors }: { id: string; errors: Record<string, string> }) {
  return errors[id] ? <span id={errorId(id)} className="wizard__error">{errors[id]}</span> : null;
}

export function RevisionStep({ form, set, revisions, head, options }: Pick<StepProps, "form" | "set"> & { revisions: Rev[]; head: string | null; options: DrawingOptions | null }) {
  const size = options && sizeText(options.part.size_mm);
  const warning = options && holeWarning(options.part);
  return (
    <>
      <label className="field"><span>Part revision to draw</span>
        <select className="input" value={form.revision} onChange={(e) => set({ revision: e.target.value })}>
          {revisions.map((r) => <option key={r.id} value={r.id}>{revisionTag(r.number)}{r.id === head ? " (current)" : ""}</option>)}
        </select>
      </label>
      {options && (
        <ul className="facts" aria-label="Measured on the part">
          {size && <li>Size {size}</li>}
          <li>{options.part.hole_count} {options.part.hole_count === 1 ? "hole" : "holes"}</li>
        </ul>
      )}
      {warning && <div className="note sheet__warning"><span className="status"><WarnIcon /><strong>Warning</strong></span><p>{warning}</p></div>}
    </>
  );
}

export function StandardStep({ form, set, options }: StepProps) {
  const standard = options.standards.find((s) => s.id === form.standard);
  const projection = projectionOf(form, options);
  return (
    <>
      <fieldset className="fieldset"><legend>Standard</legend>
        {options.standards.map((s) => (
          <label key={s.id} className="radio"><input type="radio" name="standard" checked={form.standard === s.id} onChange={() => set({ standard: s.id as Standard, projection: null })} />{s.id}</label>
        ))}
      </fieldset>
      <fieldset className="fieldset"><legend>Projection</legend>
        {standard?.projections.map((p) => (
          <label key={p} className="radio"><input type="radio" name="projection" checked={projection === p} onChange={() => set({ projection: p })} />{PROJECTION_LABEL[p]}{p === standard.suggested_projection && standard.projections.length > 1 ? " (suggested)" : ""}</label>
        ))}
        {standard?.projections.length === 1 && <p className="muted">{standard.id} drawings are always {PROJECTION_LABEL[standard.projections[0]!]!.toLowerCase()}.</p>}
      </fieldset>
    </>
  );
}

export function SheetStep({ form, set, options }: StepProps) {
  const fits = options.proposed.scale;
  return (
    <>
      <label className="field"><span>Sheet</span>
        <select className="input" value={form.sheet} onChange={(e) => set({ sheet: e.target.value })}>
          {options.sheets.map((s) => <option key={s.id} value={s.id}>{s.id} ({s.width_mm} × {s.height_mm} mm)</option>)}
        </select>
      </label>
      <label className="field"><span>Scale</span>
        <select className="input" value={String(form.scale)} onChange={(e) => set({ scale: e.target.value === "auto" ? "auto" : Number(e.target.value) })}>
          {options.scales.map((s) => (s === "auto" ? <option key="auto" value="auto">Let the app choose</option> : <option key={s.value} value={String(s.value)}>{s.label}</option>))}
        </select>
      </label>
      {fits ? <p className="muted">The front, top, left and isometric views fit on {options.proposed.sheet} at {fits.label}.</p>
        : <div className="note sheet__warning"><span className="status"><WarnIcon /><strong>Warning</strong></span><p>The front, top, left and isometric views fit on {options.proposed.sheet} at no standard scale. Choose a larger sheet, or fewer views in the next step.</p></div>}
    </>
  );
}

function ProposalRow({ p, form, set, errors }: { p: Proposal } & Pick<StepProps, "form" | "set" | "errors">) {
  const key = proposalKey(p);
  const blocked = blockedBy(p, form);
  const checked = !blocked && form.picked.includes(key);
  const about = p.kind === "section" ? "Section" : "Detail";
  const reason = `why-${inputId(key)}`;
  return (
    <li className="wizard__proposal">
      <label className="radio">
        <input type="checkbox" checked={checked} disabled={blocked !== null} aria-describedby={reason}
          onChange={(e) => set({ picked: e.target.checked ? [...form.picked, key] : form.picked.filter((k) => k !== key) })} />
        {about}{p.feature ? ` of ${p.feature}` : ""}
      </label>
      <div id={reason}><p className="muted">{sentence(p.reason)}</p>{blocked && <p className="wizard__blocked">{blocked}.</p>}</div>
      {checked && p.kind === "detail" && (
        <Field id={`radius:${key}`} label="Radius of the enlarged area, in mm on the part (required)" errors={errors}>
          <input className="input" inputMode="decimal" autoComplete="off" value={form.radius[key] ?? ""} onChange={(e) => set({ radius: { ...form.radius, [key]: e.target.value } })} {...tied(`radius:${key}`, errors)} />
        </Field>
      )}
    </li>
  );
}

export function ViewsStep({ form, set, options, errors }: StepProps) {
  const toggle = (d: Direction, on: boolean) => set({ directions: on ? [...form.directions, d] : form.directions.filter((x) => x !== d) });
  const extras = extraProposals(options);
  return (
    <>
      <fieldset className="fieldset" {...tied("views", errors)} tabIndex={-1}><legend>Views</legend>
        {DIRECTIONS.map((d) => {
          const why = viewReason(options, d);
          return (
            <div key={d}>
              <label className="radio"><input type="checkbox" checked={form.directions.includes(d)} onChange={(e) => toggle(d, e.target.checked)} aria-describedby={why ? `why-${d}` : undefined} />{fieldLabel(d)}</label>
              {why && <p id={`why-${d}`} className="muted">Proposed: {why}</p>}
            </div>
          );
        })}
        <FieldError id="views" errors={errors} />
      </fieldset>
      <fieldset className="fieldset"><legend>Hidden edges</legend>
        <label className="radio"><input type="checkbox" checked={showsHidden(form, options)} onChange={(e) => set({ hidden: e.target.checked })} aria-describedby="why-hidden" />Show hidden edges in the front, top and side views</label>
        <p id="why-hidden" className="muted">{sentence(hiddenProposal(options)?.reason ?? "")}</p>
      </fieldset>
      <fieldset className="fieldset"><legend>Sections and details proposed by the app</legend>
        {extras.length === 0 ? <p className="muted">None for this part.</p> : <ul className="plain-list">{extras.map((p, i) => <ProposalRow key={`${proposalKey(p)}-${i}`} p={p} form={form} set={set} errors={errors} />)}</ul>}
      </fieldset>
    </>
  );
}

export function TextsStep({ form, set, options, errors }: StepProps) {
  const { required, optional } = askedFields(options);
  const field = (f: string, must: boolean) => (
    <Field key={f} id={f} label={`${fieldLabel(f)}${must ? " (required)" : ""}`} errors={errors}>
      <input className="input" type={f === "date_of_issue" ? "date" : "text"} maxLength={options.title_block.max_length} autoComplete="off" required={must}
        value={form.fields[f] ?? ""} onChange={(e) => set({ fields: { ...form.fields, [f]: e.target.value } })} {...tied(f, errors)} />
    </Field>
  );
  return (
    <>
      <div className="wizard__grid">
        {required.map((f) => field(f, true))}
        <label className="field"><span>General tolerance</span>
          <select className="input" value={form.fields.general_tolerance ?? NOT_SPECIFIED} onChange={(e) => set({ fields: { ...form.fields, general_tolerance: e.target.value } })}>
            {options.title_block.general_tolerances.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </label>
        {optional.map((f) => field(f, false))}
      </div>
      <fieldset className="fieldset"><legend>Notes</legend>
        {form.notes.length === 0 && <p className="muted">No notes.</p>}
        {form.notes.map((n, i) => (
          <div key={i} className="wizard__note">
            <Field id={`note:${i}`} label={`Note ${i + 1}`} errors={errors}>
              <textarea className="input input--lines" rows={2} value={n} maxLength={options.notes.max_length} onChange={(e) => set({ notes: form.notes.map((x, k) => (k === i ? oneLine(e.target.value) : x)) })} {...tied(`note:${i}`, errors)} />
            </Field>
            <Button variant="ghost" onClick={() => set({ notes: form.notes.filter((_, k) => k !== i) })} aria-label={`Remove note ${i + 1}`}>Remove</Button>
          </div>
        ))}
        {form.notes.length < options.notes.max_count && <Button variant="secondary" onClick={() => set({ notes: [...form.notes, ""] })}>Add a note</Button>}
      </fieldset>
    </>
  );
}

export function SummaryStep({ form, set, options, errors, locked }: StepProps & { locked: boolean }) {
  return (
    <>
      <Field id="drawing_name" label="Name of the drawing (required)" errors={errors}>
        <input className="input mono" value={form.drawingName ?? options.drawing_name} disabled={locked} maxLength={80} autoComplete="off" onChange={(e) => set({ drawingName: e.target.value })} {...tied("drawing_name", errors)} />
      </Field>
      <table className="table wizard__summary" aria-label="Summary">
        <tbody>
          {summaryRows(form, options).map(([k, v]) => <tr key={k}><th scope="row">{k}</th><td className="sheet__text wizard__lines">{v}</td></tr>)}
          {Object.entries(form.fields).filter(([k, v]) => k !== "general_tolerance" && v.trim()).map(([k, v]) => <tr key={k}><th scope="row">{fieldLabel(k)}</th><td className="sheet__text">{v}</td></tr>)}
        </tbody>
      </table>
    </>
  );
}
