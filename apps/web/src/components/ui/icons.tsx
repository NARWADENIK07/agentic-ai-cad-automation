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
export const DashboardIcon = () => <Icon><rect x="3.5" y="3.5" width="5.5" height="5.5" rx="1" /><rect x="11" y="3.5" width="5.5" height="5.5" rx="1" /><rect x="3.5" y="11" width="5.5" height="5.5" rx="1" /><rect x="11" y="11" width="5.5" height="5.5" rx="1" /></Icon>;
export const FolderIcon = () => <Icon><path d="M3 6a1.5 1.5 0 011.5-1.5h3L9.5 7h6A1.5 1.5 0 0117 8.5v6a1.5 1.5 0 01-1.5 1.5h-11A1.5 1.5 0 013 14.5z" /></Icon>;
export const ChatsIcon = () => <Icon><path d="M4.5 4h11A1.5 1.5 0 0117 5.5v7a1.5 1.5 0 01-1.5 1.5H9l-3.5 2.8V14h-1A1.5 1.5 0 013 12.5v-7A1.5 1.5 0 014.5 4z" /></Icon>;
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
export const CheckIcon = () => <Icon><path d="M4.5 10.5l3.5 3.5 7.5-8" /></Icon>;
export const CrossIcon = () => <Icon><path d="M5.5 5.5l9 9M14.5 5.5l-9 9" /></Icon>;
export const WarnIcon = () => <Icon><path d="M10 3.5l7 12.5H3z" /><path d="M10 8.5v3.5M10 14h.01" /></Icon>;
export const CopyIcon = () => <Icon><rect x="7" y="7" width="9" height="9" rx="1.5" /><path d="M13 7V5.5A1.5 1.5 0 0011.5 4h-6A1.5 1.5 0 004 5.5v6A1.5 1.5 0 005.5 13H7" /></Icon>;
export const StopIcon = () => <Icon><rect x="5.5" y="5.5" width="9" height="9" rx="1.5" fill="currentColor" /></Icon>;
export const RetryIcon = () => <Icon><path d="M15.5 10a5.5 5.5 0 11-1.6-3.9M15.5 4v3.5H12" /></Icon>;
export const DashIcon = () => <Icon><path d="M5 10h10" /></Icon>;
