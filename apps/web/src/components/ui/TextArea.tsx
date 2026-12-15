import { forwardRef, useCallback, useLayoutEffect, useRef, type KeyboardEvent, type TextareaHTMLAttributes } from "react";

export interface TextAreaProps extends Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "rows"> {
  /** Grows with its content up to this many lines, then scrolls. Default 8 (DESIGN_SYSTEM section 5). */
  maxRows?: number;
  /** Enter calls this; Shift+Enter inserts a newline. Omit for a plain multi-line field. */
  onSubmit?: () => void;
}

export const TextArea = forwardRef<HTMLTextAreaElement, TextAreaProps>(function TextArea(
  { maxRows = 8, onSubmit, onKeyDown, onInput, className = "", value, ...rest },
  forwarded,
) {
  const inner = useRef<HTMLTextAreaElement | null>(null);
  const setRef = useCallback(
    (el: HTMLTextAreaElement | null) => {
      inner.current = el;
      if (typeof forwarded === "function") forwarded(el);
      else if (forwarded) forwarded.current = el;
    },
    [forwarded],
  );

  const grow = useCallback(() => {
    const el = inner.current;
    if (!el) return;
    const line = parseFloat(getComputedStyle(el).lineHeight) || 22;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, line * maxRows)}px`;
  }, [maxRows]);

  useLayoutEffect(grow, [grow, value]);

  const keydown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    onKeyDown?.(e);
    if (e.defaultPrevented || !onSubmit) return;
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      onSubmit();
    }
  };

  return (
    <textarea
      ref={setRef}
      rows={1}
      className={`ui-textarea ${className}`.trim()}
      value={value}
      onKeyDown={keydown}
      onInput={(e) => {
        onInput?.(e);
        grow();
      }}
      {...rest}
    />
  );
});
