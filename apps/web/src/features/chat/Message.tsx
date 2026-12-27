import { useEffect, useState } from "react";
import { IconButton } from "../../components/ui/Button";
import { CopyIcon } from "../../components/ui/icons";
import { useToast } from "../../components/ui/Toast";
import type { AttachedDrawing } from "./model";

const reduced = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Reveals text in small steps with a soft caret. With reduced motion, or `animate=false`, the whole text shows at once. */
export function StreamingText({ text, animate }: { text: string; animate: boolean }) {
  const [shown, setShown] = useState(animate && !reduced() ? 0 : text.length);
  useEffect(() => {
    if (shown >= text.length) return;
    const id = requestAnimationFrame(() => setShown((n) => Math.min(text.length, n + 3)));
    return () => cancelAnimationFrame(id);
  }, [shown, text]);
  return (
    <>
      {text.slice(0, shown)}
      {shown < text.length && <span className="caret" aria-hidden="true" />}
    </>
  );
}

export function UserMessage({ text, drawing = null }: { text: string; drawing?: AttachedDrawing | null }) {
  return (
    <div className="msg msg--user">
      <p>
        {text}
        {drawing && <span className="msg__file">Drawing: {drawing.name}{drawing.deleted ? " (original deleted)" : ""}</span>}
      </p>
    </div>
  );
}

export function AssistantMessage({ text, animate }: { text: string; animate: boolean }) {
  const toast = useToast();
  const copy = () => {
    void navigator.clipboard?.writeText(text).then(() => toast.show("Copied"), () => toast.show("Copy failed. Select the text and copy it."));
  };
  return (
    <div className="msg msg--assistant">
      <p className="prose">
        <StreamingText text={text} animate={animate} />
      </p>
      <IconButton aria-label="Copy message" className="msg__copy" onClick={copy}>
        <CopyIcon />
      </IconButton>
    </div>
  );
}
