import { useRef, type KeyboardEvent, type PointerEvent } from "react";

export interface ResizeHandleProps {
  /** Current size in px of the thing being resized. */
  value: number;
  min: number;
  max: number;
  onChange: (px: number) => void;
  label: string;
  /** True when dragging left should grow the target (a panel on the right edge). */
  invert?: boolean;
  step?: number;
}

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));

/** Vertical splitter: drag with a pointer, or focus it and use the arrow keys (Home/End jump to the limits). */
export function ResizeHandle({ value, min, max, onChange, label, invert = false, step = 16 }: ResizeHandleProps) {
  const drag = useRef<{ x: number; start: number } | null>(null);

  const down = (e: PointerEvent<HTMLDivElement>) => {
    drag.current = { x: e.clientX, start: value };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    const dx = e.clientX - drag.current.x;
    onChange(clamp(drag.current.start + (invert ? -dx : dx), min, max));
  };
  const up = (e: PointerEvent<HTMLDivElement>) => {
    drag.current = null;
    e.currentTarget.releasePointerCapture?.(e.pointerId);
  };
  const key = (e: KeyboardEvent) => {
    const grow = invert ? "ArrowLeft" : "ArrowRight";
    const shrink = invert ? "ArrowRight" : "ArrowLeft";
    if (e.key === grow) onChange(clamp(value + step, min, max));
    else if (e.key === shrink) onChange(clamp(value - step, min, max));
    else if (e.key === "Home") onChange(min);
    else if (e.key === "End") onChange(max);
    else return;
    e.preventDefault();
  };

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={Math.round(value)}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      className="ui-resize"
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onKeyDown={key}
    />
  );
}
