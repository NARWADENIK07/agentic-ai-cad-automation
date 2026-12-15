import { useState } from "react";
import { ChipButton } from "../../components/ui/Chip";
import { IconButton } from "../../components/ui/Button";
import { SendIcon } from "../../components/ui/icons";
import { TextArea } from "../../components/ui/TextArea";

const SUGGESTIONS = ["Create a mounting plate", "Open a STEP file", "Change a hole diameter"];

/**
 * Empty state: serif greeting, composer, three suggestion chips (DESIGN_SYSTEM section 4).
 * Sending is wired in F16; until then a chip only fills the field and Send stays disabled.
 */
export function Home({ onSend }: { onSend?: (text: string) => void }) {
  const [text, setText] = useState("");
  const send = () => {
    const t = text.trim();
    if (t && onSend) {
      onSend(t);
      setText("");
    }
  };
  return (
    <div className="convo">
      <h1 className="greeting">What are we designing today?</h1>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <TextArea aria-label="Describe a part or a change" placeholder="Describe a part or a change…" value={text} onChange={(e) => setText(e.target.value)} onSubmit={onSend ? send : undefined} />
        <div className="composer__bar">
          <IconButton type="submit" className="send" aria-label="Send" disabled={!onSend || !text.trim()}>
            <SendIcon />
          </IconButton>
        </div>
      </form>
      <div className="suggestions" role="group" aria-label="Suggestions">
        {SUGGESTIONS.map((s) => (
          <ChipButton key={s} onClick={() => setText(s)}>{s}</ChipButton>
        ))}
      </div>
    </div>
  );
}
