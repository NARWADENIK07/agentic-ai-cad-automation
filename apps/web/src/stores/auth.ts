import { create } from "zustand";
import { api, ApiError, sameSession, setTokenSource, type Profile, type TokenPair } from "../services/api";
import { useDraft } from "./draft";
import { useTheme } from "./theme";

const REFRESH_KEY = "cadstudio.refresh";

type Status = "loading" | "signed_out" | "signed_in";

interface AuthState {
  status: Status;
  profile: Profile | null;
  accessToken: string | null;
  /** Resume a session on page load: refresh token -> new pair -> profile. In local mode the API answers without a token. */
  bootstrap: () => Promise<void>;
  signIn: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, displayName: string) => Promise<void>;
  signOut: () => Promise<void>;
}

let refreshing: Promise<string | null> | null = null;

export const useAuth = create<AuthState>((set, get) => {
  const accept = async (pair: TokenPair) => {
    localStorage.setItem(REFRESH_KEY, pair.refresh_token);
    set({ accessToken: pair.access_token });
    const profile = await api.me();
    useTheme.getState().forUser(profile.id);
    set({ profile, status: "signed_in" });
  };

  /** One refresh at a time; the server rotates the token, so parallel refreshes would trip reuse detection. */
  const refresh = (): Promise<string | null> => {
    const stored = localStorage.getItem(REFRESH_KEY);
    if (!stored) return Promise.resolve(null);
    const same = sameSession(); // a late answer must not touch the sign-in of the next person
    if (refreshing) return refreshing;
    const mine: Promise<string | null> = api
      .refresh(stored)
      .then((pair) => {
        if (!same()) return null;
        localStorage.setItem(REFRESH_KEY, pair.refresh_token);
        set({ accessToken: pair.access_token });
        return pair.access_token;
      })
      .catch(() => {
        if (!same()) return null;
        localStorage.removeItem(REFRESH_KEY);
        set({ accessToken: null, profile: null, status: "signed_out" });
        return null;
      })
      .finally(() => {
        if (refreshing === mine) refreshing = null;
      });
    refreshing = mine;
    return mine;
  };

  setTokenSource({ access: () => get().accessToken, refresh });

  return {
    status: "loading",
    profile: null,
    accessToken: null,
    bootstrap: async () => {
      try {
        if (localStorage.getItem(REFRESH_KEY) && !(await refresh())) return;
        const profile = await api.me(); // local mode needs no token
        useTheme.getState().forUser(profile.id);
        set({ profile, status: "signed_in" });
      } catch (e) {
        if (!(e instanceof ApiError) || e.status !== 401) console.warn("session check failed", e instanceof ApiError ? e.code : "unknown");
        set({ profile: null, status: "signed_out" });
      }
    },
    signIn: async (email, password) => accept(await api.login({ email, password })),
    register: async (email, password, displayName) => {
      await api.register({ email, password, display_name: displayName });
      await accept(await api.login({ email, password }));
    },
    signOut: async () => {
      try {
        await api.logout();
      } catch {
        /* the session may already be gone; sign out locally either way */
      }
      localStorage.removeItem(REFRESH_KEY);
      useTheme.getState().forUser(null);
      useDraft.getState().clear();
      refreshing = null;
      set({ accessToken: null, profile: null, status: "signed_out" });
    },
  };
});
