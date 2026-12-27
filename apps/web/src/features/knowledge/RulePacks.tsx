import { useRef, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import { Dialog } from "../../components/ui/Dialog";
import { useToast } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { knowledgeApi, type RulePack } from "../../services/knowledge-api";
import { can } from "../workspace/model";
import { Async, Empty, useLoad } from "../workspace/ui";
import { ruleText } from "./model";

const nameOf = (p: RulePack) => p.title ?? p.pack_id;

/** Limits that the project's owners chose: list with rules, upload, deactivate. */
export function RulePacks({ projectId, role }: { projectId: string; role: string | null }) {
  const packs = useLoad(() => knowledgeApi.rulePacks(projectId), `rules:${projectId}`);
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [leaving, setLeaving] = useState<RulePack | null>(null);
  const [leaveError, setLeaveError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const edit = can(role, "edit_knowledge");

  const upload = async (file: File) => {
    setBusy(true);
    setError(null);
    try {
      const pack = await knowledgeApi.addRulePack(projectId, file, crypto.randomUUID());
      toast.show(`Added ${nameOf(pack)}`);
      packs.reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The rule pack was not added. Retry in a moment.");
    } finally {
      setBusy(false);
    }
  };
  const deactivate = async () => {
    if (!leaving) return;
    setBusy(true);
    setLeaveError(null);
    try {
      await knowledgeApi.deactivateRulePack(projectId, leaving.id);
      toast.show("Deactivated rule pack");
      setLeaving(null);
      packs.reload();
    } catch (e) {
      setLeaveError(e instanceof ApiError ? e.message : "The rule pack is still active. Retry in a moment.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label="Rule packs" className="knowledge__section">
      <div className="page__titlerow">
        <h2 className="section">Rule packs</h2>
        {edit && (
          <>
            <input ref={input} type="file" accept=".yaml,.yml" hidden data-testid="rule-pack-file" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void upload(f); }} />
            <Button disabled={busy} onClick={() => input.current?.click()}>Add rule pack</Button>
          </>
        )}
      </div>
      <p className="muted">Limits chosen by this project's owners. The measured result of every new part is checked against the active packs. A pass does not mean that the part is safe or meets a standard.</p>
      {error && <p role="alert" className="note note--danger">{error}</p>}
      <Async state={packs}>
        {(rows) =>
          rows.length === 0 ? (
            <Empty>No rule packs.{edit ? " Add a YAML file with your limits." : ""}</Empty>
          ) : (
            <ul className="knowledge__packs">
              {rows.map((p) => (
                <li key={p.id}>
                  <Card>
                    <div className="page__titlerow">
                      <h3 className="knowledge__pack">{nameOf(p)} <span className="muted">version {p.version}</span></h3>
                      <div className="page__actions">
                        <Chip tone={p.active ? "success" : "neutral"}>{p.active ? "Active" : "Not active"}</Chip>
                        {p.active && edit && <Button variant="ghost" aria-label={`Deactivate ${nameOf(p)} version ${p.version}`} onClick={() => { setLeaveError(null); setLeaving(p); }}>Deactivate</Button>}
                      </div>
                    </div>
                    {!p.integrity_ok && <p role="alert" className="note note--danger">The stored file was changed outside the app, so its rules cannot be shown.{p.active && " New parts are refused until it is deactivated."}</p>}
                    {p.rules && (
                      <details className="fold">
                        <summary>{p.rule_count} {p.rule_count === 1 ? "rule" : "rules"}</summary>
                        <ul className="facts">
                          {p.rules.map((r) => <li key={r.id}>{r.title}. <span className="muted">{ruleText(r)} · {r.severity === "fail" ? "saves nothing when missed" : "warns when missed"}</span></li>)}
                        </ul>
                      </details>
                    )}
                  </Card>
                </li>
              ))}
            </ul>
          )
        }
      </Async>
      <Dialog
        open={leaving !== null}
        onClose={() => setLeaving(null)}
        title="Deactivate this rule pack?"
        description={`New parts are no longer checked against ${leaving ? nameOf(leaving) : ""}. To use it again, upload it with a higher version number.`}
        actions={
          <>
            <Button onClick={() => setLeaving(null)}>Cancel</Button>
            <Button variant="danger" disabled={busy} onClick={() => void deactivate()}>Deactivate</Button>
          </>
        }
      >
        {leaveError && <p role="alert" className="note note--danger">{leaveError}</p>}
      </Dialog>
    </section>
  );
}
