import { useEffect, useRef, type ReactNode } from "react";
import { IconButton } from "../ui/Button";
import { CloseIcon } from "../ui/icons";
import { Tabs } from "../ui/Tabs";
import { ChecksTab, FilesTab, HistoryTab, PreviewTab, TreeTab } from "../../features/artifacts/Tabs";
import { useArtifacts, type ArtifactTab } from "../../stores/artifacts";

const TABS = [
  { id: "preview", label: "Preview" },
  { id: "tree", label: "Feature tree" },
  { id: "checks", label: "Checks" },
  { id: "files", label: "Files" },
  { id: "history", label: "History" },
] as const;

/** Right panel with the five tabs of DESIGN_SYSTEM section 5, showing the result of the last finished request (F17). */
export function ArtifactPanel({ onClose, handle }: { onClose: () => void; handle?: ReactNode }) {
  const root = useRef<HTMLElement>(null);
  const { shown, tab, setTab } = useArtifacts();

  // Esc closes the panel (unless a dialog or menu inside already took it); focus returns to what opened it.
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    root.current?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.focus();
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented) onClose();
    };
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("keydown", esc);
      previous?.focus?.();
    };
  }, [onClose]);

  return (
    <aside ref={root} className="panel" aria-label="Artifact panel">
      {handle}
      <div className="panel__head">
        <h2 className="panel__title">Artifacts</h2>
        <IconButton aria-label="Close preview" onClick={onClose}>
          <CloseIcon />
        </IconButton>
      </div>
      <Tabs
        label="Artifact views"
        value={tab}
        onChange={(id) => setTab(id as ArtifactTab)}
        tabs={TABS.map((t) => ({
          ...t,
          content: { preview: <PreviewTab shown={shown} />, tree: <TreeTab shown={shown} />, checks: <ChecksTab shown={shown} />, files: <FilesTab shown={shown} />, history: <HistoryTab shown={shown} /> }[t.id],
        }))}
      />
    </aside>
  );
}
