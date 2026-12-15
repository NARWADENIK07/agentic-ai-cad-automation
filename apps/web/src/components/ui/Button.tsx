import { forwardRef, type ButtonHTMLAttributes } from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", type = "button", className = "", ...rest },
  ref,
) {
  return <button ref={ref} type={type} className={`ui-button ui-button--${variant} ${className}`.trim()} {...rest} />;
});

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** Required: an icon has no visible text, so the label is its accessible name. */
  "aria-label": string;
}

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { type = "button", className = "", ...rest },
  ref,
) {
  return <button ref={ref} type={type} className={`ui-icon-button ${className}`.trim()} {...rest} />;
});
