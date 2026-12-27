import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Tabs } from "../../components/ui/Tabs";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type AdapterRow, type Capabilities, type Role } from "../../services/admin-api";
import { useTheme, type ThemeMode } from "../../stores/theme";
import { Assistants } from "./Assistants";
import { ROLE_LABEL, can } from "./model";
import { ProjectModel } from "./ProjectModel";
import { Async, ErrorNote, Page, useLoad } from "./ui";

function Appearance() {
  const { mode, setMode } = useTheme();
  return (
    <fieldset className="fieldset">
      <legend>Theme</legend>
      {(["light", "dark", "system"] as ThemeMode[]).map((m) => (
        <label key={m} className="radio"><input type="radio" name="theme" checked={mode === m} onChange={() => setMode(m)} /> {m === "system" ? "Match system" : m === "light" ? "Light" : "Dark"}</label>
      ))}
    </fieldset>
  );
}

function AdapterItem({ adapter }: { adapter: AdapterRow }) {
  const [caps, setCaps] = useState<Capabilities | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const probe = async () => {
    setBusy(true);
    setError(null);
    try {
      setCaps(await adminApi.capabilities(adapter.id));
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "INTERNAL_ERROR", "The adapter did not answer. Retry in a moment."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="adapter">
      <div className="adapter__head">
        <span className="mono">{adapter.id}</span>
        {adapter.default && <Chip tone="selected">Default</Chip>}
        <Button variant="secondary" onClick={() => void probe()} disabled={busy} aria-label={`Check capabilities of ${adapter.id}`}>{caps ? "Check again" : "Check capabilities"}</Button>
      </div>
      {error && <ErrorNote error={error} />}
      {caps && (
        <div data-testid={`caps-${adapter.id}`}>
          <p className="muted">CAD version {caps.cad_version} · adapter {caps.adapter_version} · export {caps.formats.export.join(", ") || "none"} · import {caps.formats.import.join(", ") || "none"}</p>
          <table className="table" aria-label={`Operations of ${adapter.id}`}>
            <thead><tr><th scope="col">Operation</th><th scope="col">Support</th><th scope="col">Note</th></tr></thead>
            <tbody>
              {Object.entries(caps.operations).map(([op, s]) => (
                <tr key={op}><th scope="row" className="mono">{op}</th><td>{s}</td><td className="muted">{caps.reasons[op] ?? ""}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </li>
  );
}

function Adapters() {
  const state = useLoad(() => adminApi.adapters(), "adapters");
  return (
    <Async state={state}>
      {(rows) => rows.length === 0 ? <p className="muted">No CAD adapters are registered.</p> : <ul className="adapters" aria-label="CAD adapters">{rows.map((a) => <AdapterItem key={a.id} adapter={a} />)}</ul>}
    </Async>
  );
}

/** The privacy cue: Local model keeps prompts on this computer; Cloud model sends them to a provider. */
function Model() {
  const state = useLoad(() => adminApi.health(), "health");
  return (
    <Async state={state}>
      {(h) =>
        h.model === null ? (
          <p className="muted">No model is configured. Set one in <span className="mono">configs/model_providers.yaml</span>, then reload.</p>
        ) : (
          <div data-testid="model-info">
            <p><Chip tone={h.model.is_local ? "success" : "warning"}>{h.model.is_local ? "Local model" : "Cloud model"}</Chip> <span className="mono">{h.model.id}</span></p>
            <p className="muted">{h.model.is_local ? "Your requests stay on this computer." : "Your request text is sent to the model provider. Do not include material you may not share."}</p>
          </div>
        )
      }
    </Async>
  );
}

function Diagnostics({ role }: { role: Role }) {
  const health = useLoad(() => adminApi.health(), "health-d");
  const admin = can(role, "read_environment");
  const env = useLoad(() => (admin ? adminApi.environment() : Promise.resolve(null)), `env:${admin}`);
  return (
    <>
      <Async state={health}>
        {(h) => <ul className="facts"><li>API <Chip tone={h.status === "ok" ? "success" : "danger"}>{h.status === "ok" ? "Ready" : h.status}</Chip></li><li>Database {h.database ?? "unknown"}</li><li>Adapters {h.adapters.join(", ") || "none"}</li></ul>}
      </Async>
      <h3 className="section">Environment</h3>
      {!admin ? (
        <p className="muted">Environment details (CAD paths and versions) are shown to admins and owners.</p>
      ) : (
        <Async state={env}>
          {(r) =>
            r && (
              <>
                <p>{r.status === "READY" ? "Ready" : "Not ready"} · {r.failed_checks} failed · {r.warning_checks} warnings</p>
                <table className="table" aria-label="Environment checks">
                  <thead><tr><th scope="col">Check</th><th scope="col">Result</th><th scope="col">Details</th></tr></thead>
                  <tbody>
                    {r.checks.map((c) => (
                      <tr key={c.id}>
                        <th scope="row">{c.name}</th>
                        <td><Chip tone={c.status === "PASS" ? "success" : c.status === "FAIL" ? "danger" : "warning"}>{c.status === "PASS" ? "Pass" : c.status === "FAIL" ? "Fail" : "Warning"}</Chip></td>
                        <td className="muted">{[c.version, c.executable && `at ${c.executable}`, c.message].filter(Boolean).join(" · ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )
          }
        </Async>
      )}
    </>
  );
}

function Organization() {
  const org = useLoad(() => adminApi.organization(), "org");
  const [view, setView] = useState<typeof org.data>(null);
  const data = view ?? org.data;
  const toast = useToast();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("engineer");
  const [error, setError] = useState<string | null>(null);
  const manage = data ? can(data.role, "manage_members") : false;
  const run = async (call: () => Promise<NonNullable<typeof view>>, done: string) => {
    setError(null);
    try {
      setView(await call());
      toast.show(done);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The change failed. Retry in a moment.");
    }
  };
  const add = (e: FormEvent) => {
    e.preventDefault();
    void run(() => adminApi.addMember(email, role), "Added member").then(() => setEmail(""));
  };
  return (
    <Async state={{ ...org, data }}>
      {(o) => (
        <>
          <p>{o.name} · your role <Chip>{ROLE_LABEL[o.role]}</Chip></p>
          <table className="table" aria-label="Members">
            <thead><tr><th scope="col">Member</th><th scope="col">Role</th></tr></thead>
            <tbody>
              {o.members.map((m) => (
                <tr key={m.user_id}>
                  <th scope="row">{m.display_name || m.email}<br /><span className="muted">{m.email}</span></th>
                  <td>
                    {manage ? (
                      <select className="input" aria-label={`Role of ${m.email}`} value={m.role} onChange={(e) => void run(() => adminApi.setRole(m.user_id, e.target.value as Role), "Changed role")}>
                        {o.roles.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                      </select>
                    ) : ROLE_LABEL[m.role]}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {error && <p role="alert" className="note note--danger">{error}</p>}
          {manage ? (
            <form className="filters" onSubmit={add} aria-label="Add a member">
              <label className="field field--inline"><span>E-mail of an existing account</span><input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
              <label className="field field--inline"><span>Role</span><select className="input" value={role} onChange={(e) => setRole(e.target.value as Role)}>{o.roles.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select></label>
              <Button type="submit" variant="primary" disabled={!email}>Add member</Button>
            </form>
          ) : (
            <p className="muted">Only admins and owners change members. People must register before they can be added; invitations are not available yet.</p>
          )}
        </>
      )}
    </Async>
  );
}

export function SettingsPage() {
  const org = useLoad(() => adminApi.organization(), "org-role");
  const role = (org.data?.role ?? "viewer") as Role;
  return (
    <Page title="Settings">
      <Tabs
        label="Settings sections"
        tabs={[
          { id: "appearance", label: "Appearance", content: <Appearance /> },
          { id: "adapters", label: "CAD systems", content: <Adapters /> },
          { id: "model", label: "Model", content: <><h2 className="section">Server default</h2><Model /><ProjectModel /></> },
          { id: "assistants", label: "Assistants", content: <Assistants /> },
          { id: "diagnostics", label: "Diagnostics", content: <Diagnostics role={role} /> },
          { id: "organization", label: "Organization", content: <Organization /> },
        ]}
      />
    </Page>
  );
}
