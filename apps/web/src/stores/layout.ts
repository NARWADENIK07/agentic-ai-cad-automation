import { create } from "zustand";

/** Shell state that is not tied to a route. Widths are in px; the panel default is 45 % of the window. */
interface LayoutState {
  sidebarOpen: boolean;
  panelOpen: boolean;
  panelWidth: number | null; // null = default 45 %
  toggleSidebar: () => void;
  setSidebar: (open: boolean) => void;
  openPanel: () => void;
  closePanel: () => void;
  setPanelWidth: (px: number) => void;
}

export const useLayout = create<LayoutState>((set) => ({
  sidebarOpen: true,
  panelOpen: false,
  panelWidth: null,
  toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
  setSidebar: (sidebarOpen) => set({ sidebarOpen }),
  openPanel: () => set({ panelOpen: true }),
  closePanel: () => set({ panelOpen: false }),
  setPanelWidth: (panelWidth) => set({ panelWidth }),
}));
