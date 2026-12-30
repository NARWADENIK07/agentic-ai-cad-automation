import { useCallback, useEffect, useRef, type KeyboardEvent } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { useLayout } from "../../stores/layout";
import { useTheme } from "../../stores/theme";
import { IconButton } from "../ui/Button";
import { PanelIcon, SidebarIcon } from "../ui/icons";
import { ResizeHandle } from "../ui/ResizeHandle";
import { Tooltip } from "../ui/Tooltip";
import { ArtifactPanel } from "./ArtifactPanel";
import { Sidebar, THEME_ICON, THEME_LABEL } from "./Sidebar";
import { useBreakpoint } from "./useBreakpoint";

const PANEL_MIN = 380;
const NEXT = { light: "dark", dark: "system", system: "light" } as const;

/**
 * Three columns (DESIGN_SYSTEM sections 4 and 9). wide: sidebar 280 | conversation | inline panel.
 * mid: icon rail, panel overlays at 55 %. narrow: sidebar is a drawer, panel is a full-screen sheet.
 */
export function Shell() {
  const bp = useBreakpoint();
  const { sidebarOpen, panelOpen, panelWidth, setSidebar, toggleSidebar, openPanel, closePanel, setPanelWidth } = useLayout();
  const { mode, cycle } = useTheme();
  const main = useRef<HTMLElement>(null);
  const side = useRef<HTMLDivElement>(null);
  // The panel shows the result of the chat, so it belongs to the chat pages. Elsewhere it waits, as the user left it.
  const { pathname } = useLocation();
  const inChat = pathname === "/" || pathname.startsWith("/c/");
  const showPanel = panelOpen && inChat;

  // Sidebar is open by default only where it has room; a breakpoint change resets it.
  useEffect(() => setSidebar(bp === "wide"), [bp, setSidebar]);

  const wide = bp === "wide";
  const rail = bp === "mid" && !sidebarOpen;
  const expandedOverlay = !wide && sidebarOpen;
  const close = useCallback(() => closePanel(), [closePanel]);

  // The sidebar over the page: the focus goes into it, Esc closes it, and the focus returns to what opened it.
  const asked = useRef<"first" | "recents" | null>(null);
  const toggle = (to?: "recents") => {
    if (!wide && !sidebarOpen) asked.current = to ?? "first";
    toggleSidebar();
  };
  useEffect(() => {
    if (!asked.current) return;
    if (expandedOverlay) {
      const recents = asked.current === "recents" ? side.current?.querySelector<HTMLElement>("[data-recents] a") ?? side.current?.querySelector<HTMLElement>("[data-recents]") : null;
      (recents ?? side.current?.querySelector<HTMLElement>("a"))?.focus();
    } else {
      asked.current = null;
      (bp === "mid" ? side.current : main.current)?.querySelector<HTMLElement>("button")?.focus();
    }
  }, [expandedOverlay, bp]);
  const onSideKey = (e: KeyboardEvent) => {
    if (e.key !== "Escape" || e.defaultPrevented || !expandedOverlay) return;
    e.preventDefault(); // the panel below stays open
    setSidebar(false);
  };

  // A panel that comes back with the chat page must not take the focus: nobody opened it now.
  const waiting = useRef(false);
  const focused = typeof document === "undefined" ? null : (document.activeElement as HTMLElement | null);
  useEffect(() => {
    if (inChat && waiting.current) focused?.focus();
    waiting.current = panelOpen && !inChat;
  }); // runs after the panel's own effect

  const windowWidth = typeof window === "undefined" ? 1280 : window.innerWidth;
  const inlineWidth = Math.max(PANEL_MIN, panelWidth ?? Math.round(windowWidth * 0.45));
  const maxWidth = Math.max(PANEL_MIN, Math.round(windowWidth * 0.7));

  return (
    <div className={`shell shell--${bp}`} data-panel={showPanel ? "open" : "closed"}>
      {!wide && sidebarOpen && <div className="shell__scrim" onClick={() => setSidebar(false)} />}
      <div
        ref={side}
        onKeyDown={onSideKey}
        className={`shell__sidebar ${rail ? "shell__sidebar--rail" : ""} ${bp !== "mid" && !sidebarOpen ? "shell__sidebar--hidden" : ""} ${expandedOverlay ? "shell__sidebar--overlay" : ""}`}
        inert={bp !== "mid" && !sidebarOpen}
      >
        <Sidebar rail={rail} onToggle={toggle} onNavigate={() => !wide && setSidebar(false)} />
      </div>

      <main ref={main} className="shell__main" id="main" inert={expandedOverlay}>
        <header className="topbar">
          {!sidebarOpen && bp !== "mid" && (
            <Tooltip text="Open sidebar">
              <IconButton aria-label="Open sidebar" onClick={() => toggle()}>
                <SidebarIcon />
              </IconButton>
            </Tooltip>
          )}
          <span className="topbar__spacer" />
          <Tooltip text={`Theme: ${THEME_LABEL[mode]}`}>
            <IconButton aria-label={`Theme: ${THEME_LABEL[mode]}. Switch to ${THEME_LABEL[NEXT[mode]]}`} onClick={cycle}>
              {THEME_ICON[mode]}
            </IconButton>
          </Tooltip>
          {inChat && (
            <Tooltip text={panelOpen ? "Close preview" : "Open preview"}>
              <IconButton aria-label={panelOpen ? "Hide preview" : "Show preview"} aria-pressed={panelOpen} onClick={() => (panelOpen ? close() : openPanel())}>
                <PanelIcon />
              </IconButton>
            </Tooltip>
          )}
        </header>
        <div className="shell__scroll">
          <Outlet />
        </div>
      </main>

      {showPanel && (
        <>
          <div className="shell__panel" style={wide ? { width: inlineWidth } : undefined}>
            <ArtifactPanel
              onClose={close}
              handle={wide ? <ResizeHandle label="Resize preview panel" invert value={inlineWidth} min={PANEL_MIN} max={maxWidth} onChange={setPanelWidth} /> : null}
            />
          </div>
        </>
      )}
    </div>
  );
}
