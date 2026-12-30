import type { ReactNode } from "react";

/** Ids, codes and repeated text behind one click (F59). Never for values, assumed values, warnings, failed checks or limits. */
export function Details({ label = "Show details", children }: { label?: string; children: ReactNode }) {
  return (
    <details className="ui-details">
      <summary>{label}</summary>
      <div className="ui-details__body">{children}</div>
    </details>
  );
}
