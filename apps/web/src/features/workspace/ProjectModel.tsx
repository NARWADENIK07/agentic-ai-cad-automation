import { useEffect, useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type ModelSettings } from "../../services/admin-api";
import { useProjects } from "../../stores/projects";
import { can, formatUsd } from "./model";
import { Async, useLoad } from "./ui";

/**
 * Where the text of a request goes. "On the server's computer" is an address on the computer of the server (`is_loopback_url`,
 * llm_gateway/providers/ollama.py), which can be another computer than the one of the person.
 */
export function ModelUse({ model, text = true }: { model: { id: string; is_local: boolean }; text?: boolean }) {
  return (
    <>
      <p><Chip tone={model.is_local ? "success" : "warning"}>{model.is_local ? "Local model" : "Cloud model"}</Chip> <span className="mono">{model.id}</span></p>
      {text && <p className="muted">{model.is_local ? "Your request text goes to a model program on the server's computer." : "Your request text is sent to the model provider. Do not include material you may not share."}</p>}
    </>
  );
}

/** For members who cannot choose the model: every member may read which one the project uses. */
function UsedModel({ projectId }: { projectId: string }) {
  const state = useLoad(() => adminApi.project(projectId), `project-model:${projectId}`);
  return <Async state={state} rows={2}>{(p) => (p.model ? <ModelUse model={p.model} /> : <p className="muted">The server does not say which model this project uses.</p>)}</Async>;
}

/** The model, the consent and the daily budget of one project (F36). The server checks every value again. */
export function ModelForm({ projectId, start }: { projectId: string; start: ModelSettings }) {
  const [saved, setSaved] = useState(start);
  const [provider, setProvider] = useState(start.policy.provider ?? "");
  const [consent, setConsent] = useState(start.policy.allow_external);
  const [budget, setBudget] = useState(start.policy.daily_budget_usd?.toString() ?? "");
  const [limit, setLimit] = useState(start.policy.max_output_tokens?.toString() ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  const choice = saved.choices.find((c) => c.name === provider);
  const cloud = choice !== undefined && !choice.is_local;
  const ready = !cloud || (consent && Number(budget) > 0);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setSaved(
        await adminApi.saveModelSettings(projectId, {
          provider: provider || null,
          allow_external: cloud && consent,
          daily_budget_usd: cloud ? Number(budget) : null,
          max_output_tokens: cloud && limit ? Number(limit) : null,
        }),
      );
      toast.show("Saved");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The change was not saved. Retry in a moment.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div className="form" data-testid="project-model">
        {saved.effective ? <ModelUse model={{ id: saved.effective.model, is_local: saved.effective.is_local }} /> : <p>The chosen model is no longer offered by the server. Choose another one.</p>}
      </div>
      <form className="form" onSubmit={(e) => void save(e)} aria-label="Model of this project">
        <label className="field">
          <span>Model</span>
          <select className="input" value={provider} onChange={(e) => { setProvider(e.target.value); setConsent(false); }}>
            <option value="">Server default ({saved.server_default.model})</option>
            {provider !== "" && !choice && <option value={provider}>{provider} (no longer offered)</option>}
            {saved.choices.map((c) => (
              <option key={c.name} value={c.name} disabled={!c.selectable || (!c.is_local && !saved.external_allowed_by_server)}>
                {c.model} ({c.is_local ? "local" : "cloud"})
              </option>
            ))}
          </select>
        </label>
        {!saved.external_allowed_by_server && <p className="muted">Cloud models are switched off on this server, so the app sends no request text to a cloud model provider. The person who runs the server can change that in <span className="mono">configs/model_providers.yaml</span>.</p>}
        {provider === "" && !saved.server_default.is_local && <p className="note">The server's default is a cloud model. Requests of this project are refused until you choose a model here by name.</p>}
        {cloud && (
          <fieldset className="fieldset">
            <legend>Cloud model</legend>
            {choice && !choice.configured && <p className="note">The server has no API key for this model yet. Requests will fail until one is set.</p>}
            <p>The text of every request in this project is sent to the model provider and handled under its terms, also requests from other members and connected assistants. Everything written in a request is sent, including names and values. The web app and the server do not send your answers to clarifying questions, earlier messages, CAD files, drawings, images, text read from drawings or passages from your reference documents.</p>
            <label className="radio"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} /> I may share this project's request text with the provider</label>
            <label className="field"><span>Daily budget (US dollars)</span><input className="input" type="number" min="0.01" step="0.01" required value={budget} onChange={(e) => setBudget(e.target.value)} /></label>
            <label className="field"><span>Longest answer in tokens (optional{choice?.max_output_tokens ? `, at most ${choice.max_output_tokens}` : ""})</span><input className="input" type="number" min="1" step="1" value={limit} onChange={(e) => setLimit(e.target.value)} /></label>
            {choice?.price && <p className="muted">List price on {choice.price.as_of}: ${choice.price.input_usd_per_mtok} per million input tokens, ${choice.price.output_usd_per_mtok} per million output tokens. Costs shown here are estimates; the provider's invoice counts.</p>}
          </fieldset>
        )}
        {saved.policy.daily_budget_usd !== null && <p className="muted" data-testid="spent">Used today: {formatUsd(saved.spent_today_usd)} of {formatUsd(saved.policy.daily_budget_usd)}. The day starts at 00:00 UTC.</p>}
        {error && <p role="alert" className="note note--danger">{error}</p>}
        <div className="toolbar"><Button type="submit" variant="primary" disabled={!ready || busy}>Save model</Button></div>
      </form>
    </>
  );
}

function UsageTable({ projectId }: { projectId: string }) {
  const state = useLoad(() => adminApi.usage(projectId), `usage:${projectId}`);
  return (
    <Async state={state}>
      {(u) =>
        u.items.length === 0 ? (
          <p className="muted">No model has been called in the last 30 days. Usage appears after the first request.</p>
        ) : (
          <table className="table table--stack" aria-label="Model usage">
            <thead><tr><th scope="col">Day (UTC)</th><th scope="col">Model</th><th scope="col">Calls</th><th scope="col">Failed</th><th scope="col">Tokens in / out</th><th scope="col">Cost</th></tr></thead>
            <tbody>
              {u.items.map((r) => (
                <tr key={`${r.day}/${r.provider}/${r.model}`}>
                  <th scope="row">{r.day}</th><td data-label="Model"><span className="mono">{r.model}</span> ({r.is_local ? "local" : "cloud"})</td><td data-label="Calls">{r.calls}</td><td data-label="Failed">{r.failed_calls}</td><td data-label="Tokens in / out">{r.input_tokens} / {r.output_tokens}</td><td data-label="Cost">{formatUsd(r.cost_usd)}</td>
                </tr>
              ))}
              <tr><th scope="row">Total</th><td /><td data-label="Calls">{u.total.calls}</td><td data-label="Failed">{u.total.failed_calls}</td><td data-label="Tokens in / out">{u.total.input_tokens} / {u.total.output_tokens}</td><td data-label="Cost">{formatUsd(u.total.cost_usd)}</td></tr>
            </tbody>
          </table>
        )
      }
    </Async>
  );
}

function Policy({ projectId }: { projectId: string }) {
  const state = useLoad(() => adminApi.modelSettings(projectId), `models:${projectId}`);
  return <Async state={state}>{(s) => <ModelForm key={projectId} projectId={projectId} start={s} />}</Async>;
}

/** Shown to those who may see it: admins and owners choose the model and see the usage, reviewers see the usage. Everybody reads which model is used. */
export function ProjectModel() {
  const { items, currentId, loaded, load } = useProjects();
  useEffect(() => {
    if (!loaded) void load();
  }, [loaded, load]);
  const project = items.find((p) => p.id === currentId);
  if (!project) return null;
  const manage = can(project.role, "manage_models");
  const usage = can(project.role, "read_usage");
  return (
    <>
      <section aria-label={`Model of ${project.name}`} className="form"><h2 className="section">Project {project.name}</h2>{manage ? <Policy projectId={project.id} /> : <UsedModel projectId={project.id} />}</section>
      {usage && <section aria-label="Usage" className="form"><h2 className="section">Usage of {project.name}</h2><UsageTable projectId={project.id} /></section>}
    </>
  );
}
