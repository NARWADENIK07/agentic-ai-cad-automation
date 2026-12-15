import type { SVGProps } from "react";

/** Inline 20 px stroke icons (no icon dependency, no network). Decorative: always aria-hidden; name the button instead. */
function Icon({ children, ...rest }: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" {...rest}>
      {children}
    </svg>
  );
}

export const PlusIcon = () => <Icon><path d="M10 4v12M4 10h12" /></Icon>;
export const SidebarIcon = () => <Icon><rect x="3" y="4" width="14" height="12" rx="2" /><path d="M8 4v12" /></Icon>;
export const PanelIcon = () => <Icon><rect x="3" y="4" width="14" height="12" rx="2" /><path d="M12 4v12" /></Icon>;
export const CloseIcon = () => <Icon><path d="M5 5l10 10M15 5L5 15" /></Icon>;
export const SendIcon = () => <Icon><path d="M10 16V4M5 9l5-5 5 5" /></Icon>;
export const SunIcon = () => <Icon><circle cx="10" cy="10" r="3.5" /><path d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M4.7 15.3l1.4-1.4M13.9 6.1l1.4-1.4" /></Icon>;
export const MoonIcon = () => <Icon><path d="M16 11.5A6.5 6.5 0 018.5 4 6.5 6.5 0 1016 11.5z" /></Icon>;
export const MonitorIcon = () => <Icon><rect x="3" y="4" width="14" height="9" rx="1.5" /><path d="M7 16.5h6M10 13v3.5" /></Icon>;
export const SettingsIcon = () => <Icon><circle cx="10" cy="10" r="2.5" /><path d="M10 2.8v2M10 15.2v2M2.8 10h2M15.2 10h2M5 5l1.4 1.4M13.6 13.6L15 15M5 15l1.4-1.4M13.6 6.4L15 5" /></Icon>;
export const UserIcon = () => <Icon><circle cx="10" cy="7" r="3" /><path d="M4 16.5c.8-3 3.2-4.5 6-4.5s5.2 1.5 6 4.5" /></Icon>;
export const ChevronIcon = () => <Icon><path d="M7.5 5l5 5-5 5" /></Icon>;
