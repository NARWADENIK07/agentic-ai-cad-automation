import { create } from "zustand";
import { adminApi, type ProjectRow } from "../services/admin-api";
import { useChat } from "./chat";

const PROJECT_KEY = "cadstudio.project"; // the same key the chat store reads

interface ProjectsState {
  items: ProjectRow[];
  loaded: boolean;
  currentId: string | null;
  load: () => Promise<void>;
  select: (id: string) => void;
  create: (name: string) => Promise<ProjectRow>;
}

/** The project list for the sidebar and the working project. Selecting a project also points the chat at it. */
export const useProjects = create<ProjectsState>((set, get) => ({
  items: [],
  loaded: false,
  currentId: typeof localStorage === "undefined" ? null : localStorage.getItem(PROJECT_KEY),
  load: async () => {
    try {
      const items = await adminApi.projects();
      const saved = get().currentId;
      set({ items, loaded: true, currentId: items.some((p) => p.id === saved) ? saved : (items[0]?.id ?? null) });
    } catch {
      set({ loaded: true });
    }
  },
  select: (id) => {
    localStorage.setItem(PROJECT_KEY, id);
    set({ currentId: id });
    const chat = useChat.getState();
    if (chat.projectId !== id) {
      chat.reset();
      useChat.setState({ projectId: id });
      void chat.refreshRecents();
    }
  },
  create: async (name) => {
    const row = await adminApi.createProject(name.trim());
    set((s) => ({ items: [...s.items, row] }));
    get().select(row.id);
    return row;
  },
}));
