import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type AssistantToken, type NewAssistantToken } from "../../services/admin-api";
import { useAuth } from "../../stores/auth";
import { useProjects } from "../../stores/projects";
import { formatWhen } from "./model";
import { Async, useLoad } from "./ui";

const TONE = { active: "success", expired: "warning", revoked: "neutral" } as const;
const LABEL = { active: "Active", expired: "Expired", revoked: "Revoked" } as const;

/** The token itself. The server never shows it again, so it stays until the person closes it. */
function Created({ token, onDone }: { token: NewAssistantToken; onDone: () => void }) {
  const toast = useToast();
  const copy = () => {
    const failed = () => toast.show("Copy failed. Select the token and copy it.");
    if (!navigator.clipboard) return failed();
    void navigator.clipboard.writeText(token.token).then(() => toast.show("Copied"), failed);
  };
  return (
    <div className="note" role="status" data-testid="new-token">
      <p>Token of {token.name}. Copy it now, it is shown only once.</p>
      <p className="mono" style={{ overflowWrap: "anywhere" }}>{token.token}</p>
      <div className="card__actions">
        <Button variant="primary" onClick={copy}>Copy token</Button>
        <Button variant="ghost" onClick={onDone}>Done</Button>
      </div>
    </div>
  );
}

function Tokens() {
  const profile = useAuth((s) => s.profile);
  const projects = useProjects((s) => s.items);
  const state = useLoad(() => adminApi.assistantTokens(), "assistants");
  const toast = useToast();
  const [name, setName] = useState("");
  const [organization, setOrganization] = useState("");
  const [created, setCreated] = useState<NewAssistantToken | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const organizations = profile?.organizations ?? [];
  const projectsOf = (id: string) => projects.filter((p) => p.organization_id === id).map((p) => p.name).join(", ") || "no projects yet";

  const run = async (call: () => Promise<void>) => {
    setError(null);
    setBusy(true);
    try {
      await call();
      state.reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The change failed. Retry in a moment.");
    } finally {
      setBusy(false);
    }
  };
  const create = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      setCreated(await adminApi.createAssistantToken(name.trim(), organization || undefined));
      setName("");
    });
  };
  const revoke = (t: AssistantToken) =>
    void run(async () => {
      await adminApi.revokeAssistantToken(t.id);
      setCreated((c) => (c?.id === t.id ? null : c));
      toast.show(`Revoked ${t.name}`);
    });

  return (
    <>
      {created && <Created token={created} onDone={() => setCreated(null)} />}
      <form className="filters" onSubmit={create} aria-label="Create an assistant token">
        <label className="field field--inline"><span>Name of the assistant</span><input className="input" required maxLength={80} placeholder="Claude Desktop" value={name} onChange={(e) => setName(e.target.value)} /></label>
        {organizations.length > 1 && (
          <label className="field field--inline"><span>For the projects</span>
            <select className="input" value={organization} onChange={(e) => setOrganization(e.target.value)}>
              {organizations.map((o, i) => <option key={o.id} value={i === 0 ? "" : o.id}>{projectsOf(o.id)}</option>)}
            </select>
          </label>
        )}
        <Button type="submit" variant="primary" disabled={busy || !name.trim()}>Create token</Button>
      </form>
      {error && <p role="alert" className="note note--danger">{error}</p>}
      <Async state={{ ...state, loading: state.loading && state.data === null }}>
        {(rows) =>
          rows.length === 0 ? (
            <p className="muted">No assistant has access.</p>
          ) : (
            <table className="table table--stack" aria-label="Assistant tokens">
              <thead><tr><th scope="col">Assistant</th><th scope="col">Status</th><th scope="col">Last used</th><th scope="col">Expires</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>
                {rows.map((t) => (
                  <tr key={t.id}>
                    <th scope="row">{t.name}</th>
                    <td data-label="Status"><Chip tone={TONE[t.status]}>{LABEL[t.status]}</Chip></td>
                    <td data-label="Last used">{t.last_used_at ? formatWhen(t.last_used_at) : "Never"}</td>
                    <td data-label="Expires">{formatWhen(t.expires_at)}</td>
                    <td>{t.status === "active" && <Button variant="secondary" disabled={busy} onClick={() => revoke(t)} aria-label={`Revoke ${t.name}`}>Revoke</Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        }
      </Async>
    </>
  );
}

/** Tokens for programs such as Claude Desktop (F58). They propose; the person approves here. */
export function Assistants() {
  const local = useAuth((s) => s.profile?.mode === "local");
  return (
    <>
      <p>Let Claude or another assistant propose parts in your projects. It can read, propose and answer questions. Its token cannot approve: you do that here, signed in.</p>
      {!local && <p>Anyone who has a token can use it until it expires or you revoke it.</p>}
      {local ? <p className="muted">This server runs in local mode, without sign-in. Assistants need a server where you sign in, because in local mode they could approve their own plans.</p> : <Tokens />}
    </>
  );
}
