import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";

export type ChipTone = "neutral" | "selected" | "warning" | "success" | "danger";

interface Common {
  tone?: ChipTone;
  icon?: ReactNode;
}

/** A static label (provenance, revision, status). */
export function Chip({ tone = "neutral", icon, className = "", children, ...rest }: Common & HTMLAttributes<HTMLSpanElement>) {
  return (
    <span className={`ui-chip ui-chip--${tone} ${className}`.trim()} {...rest}>
      {icon}
      {children}
    </span>
  );
}

/** A chip that acts, for suggestions and quick answers. */
export function ChipButton({ tone = "neutral", icon, className = "", children, type = "button", ...rest }: Common & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type={type} className={`ui-chip ui-chip--${tone} ui-chip--action ${className}`.trim()} {...rest}>
      {icon}
      {children}
    </button>
  );
}
