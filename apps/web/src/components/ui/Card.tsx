import type { HTMLAttributes } from "react";

/** Hairline-bordered surface, 16 px radius, no shadow (DESIGN_SYSTEM section 2). */
export function Card({ className = "", ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`ui-card ${className}`.trim()} {...rest} />;
}
