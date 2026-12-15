import type { CSSProperties } from "react";

/** Pulsing placeholder on `--surface-sunken`; no shimmer. Decorative, hidden from assistive tech. */
export function Skeleton({ width = "100%", height = 16, style }: { width?: number | string; height?: number | string; style?: CSSProperties }) {
  return <span className="ui-skeleton" aria-hidden="true" style={{ width, height, ...style }} />;
}
