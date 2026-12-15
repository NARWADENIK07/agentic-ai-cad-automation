import { useEffect, useRef, type ReactNode } from "react";
import { IconButton } from "../ui/Button";
import { CloseIcon } from "../ui/icons";
import { Tabs } from "../ui/Tabs";

const EMPTY: Record<string, string> = {
  preview: "Nothing to preview yet. Describe a part to create the first one.",
  tree: "No features yet. The feature tree appears after the first model is built.",
  checks: "No checks yet. Validation results appear after a model is built.",
  files: "No files yet. Exports and revisions appear here.",
  history: "No history yet. Approved changes appear here.",
};
const TABS = [
  { id: "preview", label: "Preview" },
  { id: "tree", label: "Feature tree" },
  { id: "checks", label: "Checks" },
  { id: "files", label: "Files" },
  { id: "history", label: "History" },
];

/** Right panel with the five tabs of DESIGN_SYSTEM section 5. Content arrives in F17/F18; each tab has an empty state now. */
export function ArtifactPanel({ onClose, handle }: { onClose: () => void; handle?: ReactNode }) {
  const root = useRef<HTMLElement>(null);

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
      <Tabs label="Artifact views" tabs={TABS.map((t) => ({ ...t, content: <p className="muted">{EMPTY[t.id]}</p> }))} />
    </aside>
  );
}
