/** Labelled fields with their error, used by the wizard and the layout editor (F33). */
const slug = (id: string) => id.replace(/[^a-z0-9]+/gi, "-");
const errorId = (id: string) => `err-${slug(id)}`;
export const inputId = (id: string) => `in-${slug(id)}`;

/** The attributes that tie a field to its error. */
export const tied = (id: string, errors: Record<string, string>) => ({ id: inputId(id), "aria-invalid": errors[id] ? true : undefined, "aria-describedby": errors[id] ? errorId(id) : undefined });

/** A labelled field with its error below. The error is outside the label, so it is read as the description only. */
export function Field({ id, label, errors, children }: { id: string; label: string; errors: Record<string, string>; children: React.ReactNode }) {
  return <div className="field wizard__field"><label htmlFor={inputId(id)}>{label}</label>{children}<FieldError id={id} errors={errors} /></div>;
}
export function FieldError({ id, errors }: { id: string; errors: Record<string, string> }) {
  return errors[id] ? <span id={errorId(id)} className="wizard__error">{errors[id]}</span> : null;
}
