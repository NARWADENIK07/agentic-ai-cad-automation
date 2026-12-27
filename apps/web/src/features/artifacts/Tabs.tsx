import { lazy, Suspense, useEffect, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { Skeleton } from "../../components/ui/Skeleton";
import { useToast } from "../../components/ui/Toast";
import { CheckIcon, CrossIcon, DashIcon, WarnIcon } from "../../components/ui/icons";
import { ApiError, requestBytes } from "../../services/api";
import { chatApi, type ArtifactView, type RevisionView } from "../../services/chat-api";
import { previewOf, type Shown } from "../../stores/artifacts";
import { useChat } from "../../stores/chat";
import { checkLabel, formatCheckValue, tolerancesOf } from "../chat/model";
import { fileLabel, fileName, formatSize, modelSize, revisionTag, sizeText, summarize, textAlternative, treeRows } from "./model";
import { PREVIEW_LABEL } from "./viewer-label";
import "./artifacts.css";

// three.js is large: the chat never loads it, only an open Preview tab does.
const Viewer = lazy(() => import("./Viewer"));

const RESULT = {
  pass: ["Pass", <CheckIcon key="p" />, "ok"],
  fail: ["Fail", <CrossIcon key="f" />, "bad"],
  warn: ["Warning", <WarnIcon key="w" />, "warn"],
  unmeasured: ["Not measured", <DashIcon key="u" />, "warn"],
} as const;

export const EMPTY: Record<string, string> = {
  preview: "Nothing to preview yet. Describe a part to create the first one.",
  tree: "No features yet. The feature tree appears after the first model is built.",
  checks: "No checks yet. Validation results appear after a model is built.",
  files: "No files yet. Exports and revisions appear here.",
  history: "No history yet. Approved changes appear here.",
};

export function PreviewTab({ shown }: { shown: Shown | null }) {
  const [measured, setMeasured] = useState<[number, number, number] | null>(null);
  const preview = previewOf(shown);
  useEffect(() => setMeasured(null), [preview?.id]);
  if (!shown) return <p className="muted">{EMPTY.preview}</p>;
  const found = modelSize(shown.report, preview);
  return (
    <div className="artifact-preview">
      {preview?.preview_url ? (
        <Suspense fallback={<Skeleton width="100%" height={260} />}>
          <Viewer url={preview.preview_url} sha256={preview.sha256} onMeasured={setMeasured} />
        </Suspense>
      ) : (
        <div className="viewer__empty card" role="status" data-testid="no-preview">
          <p>No 3D preview for this result.</p>
          <p className="muted">{shown.report.limitations.find((l) => l.startsWith("No 3D preview")) ?? "This adapter did not produce a preview mesh."} The size and checks below are still measured.</p>
          <p className="muted">{PREVIEW_LABEL}</p>
        </div>
      )}
      <section aria-label="Dimensions and facts" className="artifact-facts" data-testid="text-alternative">
        <p className="mono artifact-facts__size" data-testid="size-text">{found ? sizeText(found.size) : measured ? sizeText({ x: measured[0], y: measured[1], z: measured[2] }) : "Size not measured"}</p>
        <p className="muted">{textAlternative(shown.report, preview)}</p>
      </section>
    </div>
  );
}

export function TreeTab({ shown }: { shown: Shown | null }) {
  const rows = treeRows(shown?.report.inspection);
  if (!shown || rows.length === 0) return <p className="muted">{shown ? "This result was not re-inspected, so there is no feature tree. The checks tab lists what was measured." : EMPTY.tree}</p>;
  return (
    <ol className="tree" aria-label="Features in build order" data-testid="feature-tree">
      {rows.map((r, i) => (
        <li key={r.id} className="tree__row">
          <span className="tree__n mono">{i + 1}</span>
          <div className="tree__main">
            <p><span className="mono">{r.id}</span> <Chip>{r.type}</Chip></p>
            {r.detail && <p className="muted mono">{r.detail}</p>}
            {r.upstream.length > 0 && <p className="muted">Builds on <span className="mono">{r.upstream.join(", ")}</span></p>}
            {r.state !== "valid" && <p className="result result--bad">{r.message || `State: ${r.state}`}</p>}
          </div>
          <span className={`result result--${r.state === "valid" ? "ok" : "bad"}`}>{r.state === "valid" ? <CheckIcon /> : <CrossIcon />}{r.state === "valid" ? "Valid" : "Error"}</span>
        </li>
      ))}
    </ol>
  );
}

export function ChecksTab({ shown }: { shown: Shown | null }) {
  if (!shown || shown.report.validated.length === 0) return <p className="muted">{EMPTY.checks}</p>;
  const checks = shown.report.validated.flatMap((v) => v.checks);
  const s = summarize(checks);
  const tolerances = tolerancesOf(shown.plan);
  return (
    <div className="artifact-checks">
      <p data-testid="checks-summary">
        {s.pass} of {s.total} checks passed{s.fail ? ` · ${s.fail} failed` : ""}{s.unmeasured ? ` · ${s.unmeasured} not measured` : ""}
      </p>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Check results">
        <table className="checks">
          <thead><tr><th scope="col">Check</th><th scope="col">Expected</th><th scope="col">Measured</th><th scope="col">Tolerance</th><th scope="col">Result</th></tr></thead>
          <tbody>
            {shown.report.validated.flatMap((v) =>
              v.checks.map((c) => {
                const tol = tolerances[c.id];
                const [label, icon, tone] = RESULT[c.status];
                return (
                  <tr key={`${v.source}-${c.id}`}>
                    <th scope="row">{checkLabel(c.id)}</th>
                    <td className="mono">{formatCheckValue(c.expected)}</td>
                    <td className="mono">{formatCheckValue(c.measured)}</td>
                    <td className="mono">{tol ? `±${tol.tolerance}${tol.unit ? ` ${tol.unit}` : ""}` : "—"}</td>
                    <td><span className={`result result--${tone}`}>{icon}{label}</span></td>
                  </tr>
                );
              }),
            )}
          </tbody>
        </table>
      </div>
      {shown.report.limitations.length > 0 && <ul className="limits">{shown.report.limitations.map((l) => <li key={l}>{l}</li>)}</ul>}
      <p className="muted">{shown.report.disclaimer}</p>
    </div>
  );
}

/** Saves a file the API serves. The request carries the bearer token, so a plain link would not be authorized. */
export async function downloadArtifact(artifact: ArtifactView, name: string): Promise<void> {
  const { bytes } = await requestBytes(artifact.download_url);
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/octet-stream" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function FilesTab({ shown }: { shown: Shown | null }) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  if (!shown || shown.artifacts.length === 0) return <p className="muted">{EMPTY.files}</p>;
  const save = async (a: ArtifactView) => {
    const name = fileName(a, shown.documentName);
    setBusy(a.id);
    try {
      await downloadArtifact(a, name);
      toast.show(`Downloaded ${name}`);
    } catch (e) {
      toast.show(e instanceof ApiError ? e.message : "The download failed. Retry in a moment.");
    } finally {
      setBusy(null);
    }
  };
  return (
    <ul className="files" aria-label="Files" data-testid="files">
      {shown.artifacts.map((a) => (
        <li key={a.id} className="files__row">
          <div className="files__main">
            <p>{fileLabel(a)}{a.kind === "native_revision" && <Chip tone="selected">Source of truth</Chip>}</p>
            <p className="muted mono">{fileName(a, shown.documentName)} · {formatSize(a.size_bytes)} · sha256 {a.sha256.slice(0, 12)}…</p>
          </div>
          <Button variant="secondary" onClick={() => void save(a)} disabled={busy === a.id} aria-label={`Download ${fileLabel(a)}`}>Download</Button>
        </li>
      ))}
    </ul>
  );
}

export function HistoryTab({ shown }: { shown: Shown | null }) {
  const [rows, setRows] = useState<RevisionView[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [opening, setOpening] = useState<string | null>(null);
  const toast = useToast();
  const { live, drawLive, refreshLive } = useChat();
  const project = shown?.projectId;
  const name = shown?.documentName;
  const head = shown?.report.revision?.revision_id;
  useEffect(() => {
    if (!project || !name || !head) return setRows(null);
    let live = true;
    setProblem(null);
    chatApi.revisions(project, name).then((r) => live && setRows([...r].sort((a, b) => b.number - a.number)), (e: unknown) => live && setProblem(e instanceof ApiError ? e.message : "The history could not be loaded."));
    return () => {
      live = false;
    };
  }, [project, name, head]);
  useEffect(() => {
    if (head) void refreshLive();
  }, [refreshLive, head]);
  const open = async (r: RevisionView) => {
    if (!project || !name) return;
    const title = `${name} ${revisionTag(r.number)}`;
    setOpening(r.id);
    try {
      const { shown: where } = await chatApi.showRevision(project, name, r.id);
      toast.show(where === "already_open" ? `${title} is already open in FreeCAD` : `${title} is open in FreeCAD`);
    } catch (e) {
      toast.show(e instanceof ApiError ? e.message : "FreeCAD could not be reached. Retry in a moment.");
      void refreshLive();
    } finally {
      setOpening(null);
    }
  };
  if (!shown || !head) return <p className="muted">{shown ? "This result was not saved as a revision, so it has no history." : EMPTY.history}</p>;
  if (problem) return <p role="alert" className="result result--bad">{problem}</p>;
  if (!rows) return <Skeleton width="100%" height={48} />;
  // D-077: only with the switch of the chat on; the reason is on the page, because a disabled button has no focus for a tooltip
  const off = !live?.enabled ? null : !live.available ? (live.reason ?? "FreeCAD cannot be reached.") : drawLive ? null : 'To open a version in FreeCAD, turn on "Draw in my FreeCAD window" in the chat.';
  return (
    <>
    {off && <p className="muted" id="history-freecad-off">{off}</p>}
    <ol className="history" aria-label="Revisions, newest first" data-testid="history">
      {rows.map((r) => (
        <li key={r.id} className="history__row">
          <span className="mono">{revisionTag(r.number)}</span>
          {r.id === head && <Chip tone="selected">Active</Chip>}
          <span className="muted">{r.kind === "initial" ? "Created" : r.kind} · {new Date(r.created_at).toLocaleString()}</span>
          <span className="muted">Checks: {r.validation_status ?? "not recorded"}{r.id === head ? "" : " · read-only"}</span>
          {live?.enabled && (
            <Button onClick={() => void open(r)} disabled={off !== null || opening !== null} aria-describedby={off ? "history-freecad-off" : undefined} aria-label={`Open ${revisionTag(r.number)} in FreeCAD`}>Open in FreeCAD</Button>
          )}
        </li>
      ))}
    </ol>
    </>
  );
}
