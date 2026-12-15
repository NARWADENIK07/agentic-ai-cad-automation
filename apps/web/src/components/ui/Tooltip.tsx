import { cloneElement, useEffect, useId, useState, type ReactElement } from "react";

/** Text hint on hover and keyboard focus. Esc hides it. The child receives `aria-describedby`; it must be one focusable element. */
export function Tooltip({ text, children }: { text: string; children: ReactElement<{ "aria-describedby"?: string }> }) {
  const [show, setShow] = useState(false);
  const id = useId();

  useEffect(() => {
    if (!show) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setShow(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [show]);

  return (
    <span className="ui-tooltip" onMouseEnter={() => setShow(true)} onMouseLeave={() => setShow(false)} onFocus={() => setShow(true)} onBlur={() => setShow(false)}>
      {cloneElement(children, { "aria-describedby": id })}
      <span id={id} role="tooltip" className="ui-tooltip__bubble" hidden={!show}>
        {text}
      </span>
    </span>
  );
}
