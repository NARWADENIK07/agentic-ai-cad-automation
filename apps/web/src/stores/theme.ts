import { create } from "zustand";

export type ThemeMode = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

const KEY = "cadstudio.theme";

/** Preference is stored per user (`cadstudio.theme.<userId>`); signed-out screens use the device-wide key. */
const keyFor = (userId: string | null) => (userId ? `${KEY}.${userId}` : KEY);

function systemTheme(): ResolvedTheme {
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export const resolveTheme = (mode: ThemeMode): ResolvedTheme => (mode === "system" ? systemTheme() : mode);

function readMode(userId: string | null): ThemeMode {
  const v = localStorage.getItem(keyFor(userId)) ?? localStorage.getItem(KEY);
  return v === "light" || v === "dark" || v === "system" ? v : "system";
}

function apply(mode: ThemeMode): ResolvedTheme {
  const resolved = resolveTheme(mode);
  document.documentElement.dataset.theme = resolved;
  document.documentElement.dataset.themeMode = mode;
  return resolved;
}

interface ThemeState {
  userId: string | null;
  mode: ThemeMode;
  resolved: ResolvedTheme;
  setMode: (mode: ThemeMode) => void;
  /** Cycle light -> dark -> system. */
  cycle: () => void;
  /** Load the stored preference of this user (or the device default when signed out). */
  forUser: (userId: string | null) => void;
}

export const useTheme = create<ThemeState>((set, get) => ({
  userId: null,
  mode: "system",
  resolved: "light",
  setMode: (mode) => {
    localStorage.setItem(keyFor(get().userId), mode);
    if (get().userId) localStorage.setItem(KEY, mode); // new device-wide default for the sign-in screen
    set({ mode, resolved: apply(mode) });
  },
  cycle: () => {
    const order: ThemeMode[] = ["light", "dark", "system"];
    get().setMode(order[(order.indexOf(get().mode) + 1) % order.length] ?? "system");
  },
  forUser: (userId) => {
    const mode = readMode(userId);
    set({ userId, mode, resolved: apply(mode) });
  },
}));

/** Call once at startup: apply the stored theme and follow the operating system in `system` mode. */
export function initTheme(): void {
  useTheme.getState().forUser(null);
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    const { mode } = useTheme.getState();
    if (mode === "system") useTheme.setState({ resolved: apply(mode) });
  });
}
