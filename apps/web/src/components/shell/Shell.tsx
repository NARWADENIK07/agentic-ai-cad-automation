import { useCallback, useEffect, useRef } from "react";
import { Outlet } from "react-router-dom";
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

  // Sidebar is open by default only where it has room; a breakpoint change resets it.
  useEffect(() => setSidebar(bp === "wide"), [bp, setSidebar]);

  const wide = bp === "wide";
  const rail = bp === "mid" && !sidebarOpen;
  const expandedOverlay = !wide && sidebarOpen;
  const close = useCallback(() => closePanel(), [closePanel]);

  const windowWidth = typeof window === "undefined" ? 1280 : window.innerWidth;
  const inlineWidth = Math.max(PANEL_MIN, panelWidth ?? Math.round(windowWidth * 0.45));
  const maxWidth = Math.max(PANEL_MIN, Math.round(windowWidth * 0.7));

  return (
    <div className={`shell shell--${bp}`} data-panel={panelOpen ? "open" : "closed"}>
      {!wide && sidebarOpen && <div className="shell__scrim" onClick={() => setSidebar(false)} />}
      <div
        className={`shell__sidebar ${bp !== "mid" && !sidebarOpen ? "shell__sidebar--hidden" : ""} ${expandedOverlay ? "shell__sidebar--overlay" : ""}`}
        inert={bp !== "mid" && !sidebarOpen}
      >
        <Sidebar rail={rail} onToggle={toggleSidebar} onNavigate={() => !wide && setSidebar(false)} />
      </div>

      <main ref={main} className="shell__main" id="main">
        <header className="topbar">
          {!sidebarOpen && bp !== "mid" && (
            <Tooltip text="Open sidebar">
              <IconButton aria-label="Open sidebar" onClick={toggleSidebar}>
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
          <Tooltip text={panelOpen ? "Close preview" : "Open preview"}>
            <IconButton aria-label={panelOpen ? "Hide preview" : "Show preview"} aria-pressed={panelOpen} onClick={() => (panelOpen ? close() : openPanel())}>
              <PanelIcon />
            </IconButton>
          </Tooltip>
        </header>
        <div className="shell__scroll">
          <Outlet />
        </div>
      </main>

      {panelOpen && (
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
