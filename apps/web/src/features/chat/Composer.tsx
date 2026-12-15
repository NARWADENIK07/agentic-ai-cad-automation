import { useState } from "react";
import { IconButton } from "../../components/ui/Button";
import { Chip } from "../../components/ui/Chip";
import { PlusIcon, SendIcon, StopIcon } from "../../components/ui/icons";
import { Menu } from "../../components/ui/Menu";
import { TextArea } from "../../components/ui/TextArea";
import { useChat } from "../../stores/chat";

const ADAPTER_LABEL: Record<string, string> = { freecad: "FreeCAD", mock: "Simulated CAD" };

/** Auto-growing field, attach menu, CAD system and model chips, Send that becomes Stop while a job runs (DESIGN_SYSTEM section 5). */
export function Composer({ placeholder = "Describe a part or a change…", initial = "" }: { placeholder?: string; initial?: string }) {
  const [text, setText] = useState(initial);
  const { run, send, stop, model, adapter } = useChat();
  const running = run === "running";
  const submit = () => {
    const t = text.trim();
    if (!t || running) return;
    setText("");
    void send(t);
  };
  return (
    <form className="composer" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <TextArea autoFocus={initial !== ""} aria-label="Describe a part or a change" placeholder={placeholder} value={text} onChange={(e) => setText(e.target.value)} onSubmit={submit} />
      <div className="composer__bar">
        <Menu
          label="Attach"
          up
          trigger={<PlusIcon />}
          items={[
            { id: "drawing", label: "Drawing (not available yet)", disabled: true, onSelect: () => undefined },
            { id: "step", label: "STEP file (not available yet)", disabled: true, onSelect: () => undefined },
            { id: "doc", label: "Document (not available yet)", disabled: true, onSelect: () => undefined },
          ]}
        />
        <div className="composer__chips">
          {adapter && (
            <Chip aria-label={`CAD system: ${ADAPTER_LABEL[adapter] ?? adapter}, available`}>
              <span className="dot" aria-hidden="true" />
              {ADAPTER_LABEL[adapter] ?? adapter}
            </Chip>
          )}
          {model && <Chip aria-label={`Model: ${model.is_local ? "local" : "cloud"}`}>{model.is_local ? "Local model" : "Cloud model"}</Chip>}
        </div>
        {running ? (
          <IconButton className="send" aria-label="Stop" onClick={() => void stop()}>
            <StopIcon />
          </IconButton>
        ) : (
          <IconButton type="submit" className="send" aria-label="Send" disabled={!text.trim()}>
            <SendIcon />
          </IconButton>
        )}
      </div>
    </form>
  );
}
