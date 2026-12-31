import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Details } from "../../components/ui/Details";
import { Tabs } from "../../components/ui/Tabs";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type AdapterRow, type Capabilities, type OrgView, type Role } from "../../services/admin-api";
import { useTheme, type ThemeMode } from "../../stores/theme";
import { adapterLabel, humanize } from "../chat/model";
import { Assistants } from "./Assistants";
import { ROLE_LABEL, can } from "./model";
import { ModelUse, ProjectModel } from "./ProjectModel";
import { Async, ErrorNote, Page, useLoad, type Loaded } from "./ui";

function Appearance() {
  const { mode, setMode } = useTheme();
  return (
    <fieldset className="fieldset">
      <legend>Theme</legend>
      {(["light", "dark", "system"] as ThemeMode[]).map((m) => (
        <label key={m} className="radio"><input type="radio" name="theme" checked={mode === m} onChange={() => setMode(m)} /> {m === "system" ? "Match system" : m === "light" ? "Light" : "Dark"}</label>
      ))}
      <p className="muted">Match system follows the light or dark setting of your computer.</p>
    </fieldset>
  );
}

/** Why a CAD system is away, when the server gives no reason of its own (`list_adapters`, backend/app/api/v1/system.py). */
const AWAY: Record<string, string> = { bridge: "No CAD bridge of yours is connected.", onshape: "The server has no Onshape credentials." };
const SUPPORT: Record<string, string> = { limited: "Limited", translated: "Translated", unsupported: "Unsupported" }; // another level keeps its name

/** Limits first: what is not fully supported stays in sight with its reason; full support is a count. Codes are one click away. */
function CapabilityReport({ caps, name }: { caps: Capabilities; name: string }) {
  const all = Object.entries(caps.operations);
  const partly = all.filter(([, support]) => support !== "native");
  const full = all.length - partly.length;
  return (
    <div className="form" data-testid={`caps-${caps.adapter_id}`}>
      <p>CAD version {caps.cad_version} · export {caps.formats.export.join(", ") || "none"} · import {caps.formats.import.join(", ") || "none"}</p>
      <p>{full === 1 ? "1 operation is fully supported." : `${full} operations are fully supported.`}{partly.length > 0 && ` ${partly.length === 1 ? "1 is not:" : `${partly.length} are not:`}`}</p>
      {partly.length > 0 && (
        <table className="table table--stack" aria-label={`Operations of ${name} with limits`}>
          <thead><tr><th scope="col">Operation</th><th scope="col">Support</th><th scope="col">Reason</th></tr></thead>
          <tbody>
            {partly.map(([op, support]) => (
              <tr key={op}><th scope="row">{humanize(op)}</th><td data-label="Support"><Chip tone={support === "unsupported" ? "danger" : "warning"}>{SUPPORT[support] ?? support}</Chip></td><td>{caps.reasons[op] ?? "The CAD system gave no reason."}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      <Details>
        <p className="mono">Adapter {caps.adapter_id} {caps.adapter_version}</p>
        <p className="mono">Operation codes: {all.map(([op]) => op).join(", ")}</p>
      </Details>
    </div>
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
      setError(e instanceof ApiError ? e : new ApiError(0, "INTERNAL_ERROR", "The CAD system did not answer. Retry in a moment."));
    } finally {
      setBusy(false);
    }
  };
  const name = adapterLabel(adapter.id);
  return (
    <li className="adapter">
      <div className="adapter__head">
        <span>{name}</span>
        {adapter.default && <Chip tone="selected">Default</Chip>}
        {adapter.available === false && <Chip tone="warning">Not available</Chip>}
        <Button variant="secondary" onClick={() => void probe()} disabled={busy} aria-label={`Check capabilities of ${name}`}>{caps ? "Check again" : "Check capabilities"}</Button>
      </div>
      {adapter.available === false && <p>{adapter.reason ?? AWAY[adapter.id] ?? "The server gives no reason."}</p>}
      {error && <ErrorNote error={error} />}
      {caps && <CapabilityReport caps={caps} name={name} />}
    </li>
  );
}

function Adapters() {
  const state = useLoad(() => adminApi.adapters(), "adapters");
  return (
    <Async state={state}>
      {(rows) => rows.length === 0 ? <p className="muted">This server has no CAD system.</p> : <ul className="adapters" aria-label="CAD systems">{rows.map((a) => <AdapterItem key={a.id} adapter={a} />)}</ul>}
    </Async>
  );
}

/**
 * The default of the server. It says "projects", not "your requests": a project may use another model, and a cloud model answers
 * only where it was chosen by name (`gateway_for`, backend/app/services/model_access.py).
 */
function ServerModel() {
  const state = useLoad(() => adminApi.health(), "health");
  return (
    <Async state={state}>
      {(h) =>
        h.model === null ? (
          <p className="muted">No model is configured. Set one in <span className="mono">configs/model_providers.yaml</span>, then reload.</p>
        ) : (
          <div className="form" data-testid="model-info">
            <ModelUse model={h.model} text={false} />
            <p className="muted">{h.model.is_local ? "Projects that have not chosen a model use this one. Their request text goes to a model program on the server's computer." : "A project uses this cloud model only after an admin or owner has chosen it by name. Its request text is then sent to the model provider."}</p>
          </div>
        )
      }
    </Async>
  );
}

const CHECK = { FAIL: { order: 0, label: "Fail", tone: "danger" }, WARN: { order: 1, label: "Warning", tone: "warning" }, PASS: { order: 2, label: "Pass", tone: "success" } } as const;
const checkOf = (status: string) => CHECK[status as keyof typeof CHECK] ?? CHECK.WARN;

/** Failed checks first, then warnings; all messages stay in sight. The paths of the programs are one click away. */
function Environment() {
  const env = useLoad(() => adminApi.environment(), "env");
  return (
    <Async state={env}>
      {(r) => {
        const checks = [...r.checks].sort((a, b) => checkOf(a.status).order - checkOf(b.status).order);
        const programs = checks.filter((c) => c.executable);
        return (
          <>
            <p>{r.status === "READY" ? "Ready" : "Not ready"} · {r.failed_checks} failed · {r.warning_checks} {r.warning_checks === 1 ? "warning" : "warnings"}</p>
            <table className="table table--stack" aria-label="Environment checks">
              <thead><tr><th scope="col">Check</th><th scope="col">Result</th><th scope="col">Details</th></tr></thead>
              <tbody>
                {checks.map((c) => (
                  <tr key={c.id}>
                    <th scope="row">{c.name}</th>
                    <td data-label="Result"><Chip tone={checkOf(c.status).tone}>{checkOf(c.status).label}</Chip></td>
                    <td>{[c.version, c.message].filter(Boolean).join(" · ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {programs.length > 0 && <Details>{programs.map((c) => <p key={c.id} className="mono">{c.name}: {c.executable}</p>)}</Details>}
          </>
        );
      }}
    </Async>
  );
}

/**
 * The role decides what is shown, and only once it is known: before that there is loading or the error, and no request for the details.
 * The server is the real control (`require_admin`, backend/app/api/v1/system.py).
 */
function ServerStatus({ org }: { org: Loaded<OrgView> }) {
  const health = useLoad(() => adminApi.health(), "health-d");
  return (
    <>
      <Async state={health}>
        {(h) => <ul className="facts"><li>Server <Chip tone={h.status === "ok" ? "success" : "danger"}>{h.status === "ok" ? "Ready" : h.status}</Chip></li><li>Database {h.database ?? "unknown"}</li><li>CAD systems: {h.adapters.map(adapterLabel).join(", ") || "none"}</li></ul>}
      </Async>
      <h3 className="section">Environment</h3>
      <Async state={org}>
        {(o) => can(o.role, "read_environment") ? <Environment /> : <p className="muted">Environment details (CAD paths and versions) are shown to admins and owners.</p>}
      </Async>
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
          <table className="table table--stack" aria-label="Members">
            <thead><tr><th scope="col">Member</th><th scope="col">Role</th></tr></thead>
            <tbody>
              {o.members.map((m) => (
                <tr key={m.user_id}>
                  <th scope="row">{m.display_name || m.email}<br /><span className="muted">{m.email}</span></th>
                  <td data-label="Role">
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
              <p className="muted">People must create an account before you can add them. Invitations are not available yet.</p>
            </form>
          ) : (
            <p className="muted">Only admins and owners change members.</p>
          )}
        </>
      )}
    </Async>
  );
}

export function SettingsPage() {
  const org = useLoad(() => adminApi.organization(), "org-role");
  return (
    <Page title="Settings">
      <Tabs
        label="Settings sections"
        tabs={[
          { id: "appearance", label: "Appearance", content: <div className="settings"><Appearance /></div> },
          { id: "model", label: "Model", content: <div className="settings"><ProjectModel /><h2 className="section">Server default</h2><ServerModel /></div> },
          { id: "assistants", label: "Assistants", content: <div className="settings"><Assistants /></div> },
          { id: "organization", label: "Organization", content: <div className="settings"><Organization /></div> },
          { id: "advanced", label: "Advanced", content: <div className="settings"><h2 className="section">CAD systems</h2><Adapters /><h2 className="section">Server status</h2><ServerStatus org={org} /></div> },
        ]}
      />
    </Page>
  );
}
