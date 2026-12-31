import { useId, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Details } from "../../components/ui/Details";
import { Wordmark } from "../../components/shell/Sidebar";
import { ApiError } from "../../services/api";
import { useAuth } from "../../stores/auth";

function Field({ label, hint, ...input }: { label: string; hint?: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...input} />
      {hint && <span id={`${id}-hint`} className="field__hint">{hint}</span>}
    </div>
  );
}

/** The next step for the errors that a person can act on. The first sentence is the one of the server. */
const NEXT: Record<string, string> = {
  AUTHENTICATION_REQUIRED: "Check both, then try again.",
  PERMISSION_DENIED: "Ask the person who runs the server.",
  CONFLICT: "Sign in, or use another email.",
};

/** What happened and what to do next, from the C11 error (no apology, no vague wording). */
function ErrorBox({ error }: { error: unknown }) {
  const e = error instanceof ApiError ? error : null;
  const message =
    e?.code === "RATE_LIMITED"
      ? "Too many attempts. Wait a minute, then try again."
      : (e?.message ?? "Something went wrong. Check your connection, then try again.");
  return (
    <div role="alert" className="auth__error">
      <strong>{message}</strong>
      {e && NEXT[e.code] && <span>{NEXT[e.code]}</span>}
      {e?.correlationId && <Details><span className="mono">Reference {e.correlationId}</span></Details>}
    </div>
  );
}

function AuthLayout({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="auth">
      <Card className="auth__card">
        <Wordmark />
        <h1 className="auth__title">{title}</h1>
        <p>Describe a part in plain words and get a CAD file.</p>
        {children}
      </Card>
    </main>
  );
}

function useSubmit(action: () => Promise<void>) {
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await action();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  return { error, busy, submit };
}

export function LoginPage() {
  const status = useAuth((s) => s.status);
  const signIn = useAuth((s) => s.signIn);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { error, busy, submit } = useSubmit(() => signIn(email, password));
  const back: unknown = useLocation().state; // set by RequireAuth, never read from the address
  if (status === "signed_in") return <Navigate to={typeof back === "string" ? back : "/"} replace />;
  return (
    <AuthLayout title="Sign in">
      <form className="auth__form" onSubmit={submit} noValidate={false}>
        <Field label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        {error != null && <ErrorBox error={error} />}
        <Button variant="primary" type="submit" disabled={busy}>{busy ? "Signing in" : "Sign in"}</Button>
      </form>
      <p className="auth__alt">No account yet? <Link to="/register">Create one</Link></p>
    </AuthLayout>
  );
}

export function RegisterPage() {
  const status = useAuth((s) => s.status);
  const register = useAuth((s) => s.register);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { error, busy, submit } = useSubmit(() => register(email, password, name));
  if (status === "signed_in") return <Navigate to="/" replace />;
  return (
    <AuthLayout title="Create your account">
      <form className="auth__form" onSubmit={submit}>
        <Field label="Name" hint="The name is optional." autoComplete="name" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
        <Field label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field label="Password" type="password" autoComplete="new-password" required minLength={10} maxLength={256} hint="Use 10 to 256 characters." value={password} onChange={(e) => setPassword(e.target.value)} />
        {error != null && <ErrorBox error={error} />}
        <Button variant="primary" type="submit" disabled={busy}>{busy ? "Creating account" : "Create account"}</Button>
      </form>
      <p className="auth__alt">Already have an account? <Link to="/login">Sign in</Link></p>
    </AuthLayout>
  );
}
